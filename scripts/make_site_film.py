"""Build the narrated film on the project's GitHub Pages site.

Needs the app running (start.bat) and the same dev-only packages as make_film:

    pip install playwright pillow edge-tts imageio-ffmpeg
    playwright install chromium
    python -m scripts.make_site_film                 # both languages
    python -m scripts.make_site_film --lang de --only risk returns   # redo two scenes

Output goes to site/media, which is not tracked on main: the finished site lives
on the gh-pages branch (see site/README.md).

It differs from make_film in three ways. The picture is captured frame by frame
over the DevTools protocol at 1920x1080 rather than through Playwright's
recorder, whose fixed low bitrate smears small type. Every scene is recorded on
its own, so scenes run in parallel, page loads never reach the film, and one bad
scene is redone alone. And a camera moves over the page, because the terminal's
11px type cannot be read in an embedded player at full-page scale.

The order is still narration first: each line is voiced and measured, and its
scene is then recorded to exactly that length.

The narration text is sent to Microsoft's TTS endpoint. The music is synthesised
here. The country CAPE levels on the Relative Value page are Barclays' and may
not be redistributed, so `mask_licensed` blanks them before the recording starts;
the macro scene stays on the United States, whose CAPE is Shiller's.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import math
import shutil
import time
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from scripts.make_film import SAMPLE_RATE, ffmpeg, run

BASE = "http://127.0.0.1:3100"
SITE = Path("site")
MEDIA = SITE / "media"
WORK = SITE / "_work"

W, H, FPS = 1920, 1080, 30
LEAD, TAIL, FADE = 0.9, 0.9, 0.5      # silence before and after a line, crossfade

VOICES = {
    "de": ("de-DE-TanjaNeural", "-4%"),
    "en": ("en-US-AvaMultilingualNeural", "-4%"),
}


@dataclass(frozen=True)
class Scene:
    key: str
    path: str | None                   # None: a full-frame card
    label: str
    title: dict[str, str]
    text: dict[str, str]


SCENES = [
    Scene("open", None, "", {"de": "", "en": ""}, {
        "de": "Willkommen beim Factor Terminal. Eine Forschungsumgebung für Risiko, "
              "erwartete Renditen und relative Bewertung. Jede Zahl, die Sie hier sehen, "
              "lässt sich bis zu ihrer Quelle zurückverfolgen.",
        "en": "Welcome to Factor Terminal. A research environment for risk, expected "
              "returns and relative value. Every number you are about to see can be "
              "traced back to its source."}),
    Scene("home", "/", "Overview", {
        "de": "Der aktuelle Stand auf einen Blick", "en": "Where things stand today"}, {
        "de": "Die Startseite fasst den aktuellen Stand zusammen: wie frisch die Daten "
              "sind, was das Risikomodell umfasst, und welche Einschätzung gerade am "
              "stärksten ist. Darunter liegen die Bereiche, in der Reihenfolge, in der "
              "auch die Arbeit geschieht. Erst die Daten, dann das Risiko, dann die "
              "Renditen.",
        "en": "The front page sums up where things stand: how fresh the data is, what "
              "the risk model covers, and which view is strongest right now. Below it are "
              "the sections, in the order the work happens. First the data, then risk, "
              "then returns."}),
    Scene("ops", "/ops", "Operations", {
        "de": "Eine Kette, ein Knopfdruck", "en": "One chain, one button"}, {
        "de": "Alles beginnt mit den Daten. Ein Knopfdruck aktualisiert die gesamte "
              "Kette, von den Kursen über die Zinsen bis zu den fertigen Faktoren. Und "
              "wenn eine Quelle stockt, steht das hier, statt still in den Zahlen zu "
              "verschwinden.",
        "en": "It all starts with data. One button refreshes the whole chain, from prices "
              "and yields to the finished factors. And when a source falls behind, it "
              "says so here, instead of quietly disappearing into the numbers."}),
    Scene("factors", "/factors", "Factor Explorer", {
        "de": "Vierzig Faktoren, neun Blöcke", "en": "Forty factors, nine blocks"}, {
        "de": "Das Herzstück sind vierzig tägliche Faktoren in neun Blöcken: Aktien, "
              "Zinsen, Kredit, Währungen, Rohstoffe und mehr. Zu jedem gibt es die "
              "Zeitreihe, die rollierende Volatilität und die Verteilung. Und wer wissen "
              "will, wie ein Faktor gebaut ist, öffnet einfach seine Formel.",
        "en": "At the heart of it are forty daily factors in nine blocks: equities, rates, "
              "credit, currencies, commodities and more. Each one comes with its series, "
              "its rolling volatility and its distribution. And if you want to know how a "
              "factor is built, you simply open its formula."}),
    Scene("raw", "/raw", "Raw Explorer", {
        "de": "Die Reihen vor dem Modell", "en": "The series before the model"}, {
        "de": "Auch die Rohdaten darunter sind einsehbar. So lässt sich ein Datenfehler "
              "von einem echten Markteinbruch unterscheiden.",
        "en": "The raw data underneath is open to inspection too. That is how you tell a "
              "bad print from a real market crash."}),
    Scene("matrix", "/matrix", "Covariance & PCA", {
        "de": "Wie die Faktoren zusammenhängen", "en": "How the factors move together"}, {
        "de": "Wie hängen diese Faktoren zusammen? Die Kovarianzseite zeigt ihre "
              "Korrelationen, Block für Block, und macht sichtbar, aus welchen Quellen "
              "sich das Risiko einer Anlage zusammensetzt.",
        "en": "How do these factors move together? The covariance page shows their "
              "correlations, block by block, and makes visible which sources an "
              "investment's risk is made of."}),
    Scene("loadings", "/loadings", "Loadings Lab", {
        "de": "Ein Agent schlägt vor, die Daten entscheiden",
        "en": "An agent proposes, the data decides"}, {
        "de": "Im Loadings Lab wird ein einzelnes Wertpapier zerlegt, hier Apple. Welche "
              "Modellvariante passt, entscheidet nicht das Bauchgefühl. Ein Agent schlägt "
              "Kandidaten vor, der Code bewertet sie, und das Urteil fällt auf Daten, die "
              "bei der Suche nicht verwendet wurden.",
        "en": "The Loadings Lab takes a single security apart, in this case Apple. Which "
              "version of the model fits is not left to gut feeling. An agent proposes "
              "candidates, code scores them, and the verdict is reached on data the search "
              "never used."}),
    Scene("risk", "/risk", "Risk Lens", {
        "de": "Prognose gegen Wirklichkeit", "en": "Forecast against outcome"}, {
        "de": "Dann kommt die entscheidende Frage: Stimmt die Prognose? Die Risk Lens "
              "stellt das vorhergesagte Risiko dem tatsächlich eingetretenen gegenüber. "
              "Wo das Modell besteht, steht es da. Und wo es danebenliegt, auch.",
        "en": "Then comes the question that matters: was the forecast right? The Risk Lens "
              "sets predicted risk against what actually happened. Where the model passes, "
              "it says so. And where it misses, it says that too."}),
    Scene("portfolio", "/risk#portfolio", "Risk Lens · Portfolio", {
        "de": "Vom Einzelwert zum Portfolio", "en": "From one security to a portfolio"}, {
        "de": "Dasselbe gilt für ganze Portfolios: die erwartete Schwankung, und welche "
              "Blöcke und welche Positionen das Risiko tragen.",
        "en": "The same goes for whole portfolios: the volatility to expect, and which "
              "blocks and which holdings carry the risk."}),
    Scene("returns", "/returns", "Ten-Year Forecasts", {
        "de": "Zehn Jahre, Baustein für Baustein", "en": "Ten years, block by block"}, {
        "de": "Der zweite große Bereich blickt zehn Jahre voraus. Für zwölf Anlageklassen "
              "entsteht die erwartete Rendite aus beobachtbaren Bausteinen: laufender "
              "Ertrag, Wachstum, Inflation und Bewertung. Nicht als einzelne Zahl, sondern "
              "mit einer ehrlichen Bandbreite.",
        "en": "The second major section looks ten years ahead. For twelve asset classes, the "
              "expected return is built from blocks you can observe today: income, growth, "
              "inflation and valuation. Not as a single number, but with an honest range "
              "around it."}),
    Scene("track", "/returns#track-record", "Track record", {
        "de": "Geprüft an langer Geschichte", "en": "Tested on a long history"}, {
        "de": "Wie gut diese Methode früher funktioniert hätte, zeigt der Track Record. "
              "Die amerikanischen Daten dafür reichen bis ins neunzehnte Jahrhundert "
              "zurück.",
        "en": "How well that method would have worked in the past is shown in the track "
              "record. The American data behind it reaches back into the nineteenth "
              "century."}),
    Scene("relative", "/returns/relative", "Relative Value & Timing", {
        "de": "Neun Paare, vier Signale", "en": "Nine pairs, four signals"}, {
        "de": "Kürzer gedacht wird bei Relative Value. Neun Paare, etwa europäische gegen "
              "amerikanische Aktien, werden nach Bewertung, Carry, Trend und Makroumfeld "
              "eingestuft. Daraus folgt eine klare Haltung für jedes Paar. Auf Wunsch fasst "
              "eine KI das Ergebnis zusammen, und ihre Zahlen werden gegen die Daten "
              "geprüft.",
        "en": "Relative value works on a shorter horizon. Nine pairs, such as European "
              "against American equities, are scored on value, carry, trend and the macro "
              "backdrop. What follows is a clear stance on each pair. If you like, an AI "
              "summarises the result, and its numbers are checked against the data."}),
    Scene("macro", "/returns/macro", "Macro", {
        "de": "Das Umfeld, in dem alles gelesen wird", "en": "The backdrop to every view"}, {
        "de": "Den Hintergrund liefert die Makroseite: Inflation, Wachstum, "
              "Finanzierungsbedingungen, Zinsen und Aktienmarkt, für die USA, den "
              "Euroraum, Japan und die Schwellenländer. Ein Klick auf eine Kachel zeigt den "
              "Verlauf, die Verteilung, und wo der heutige Wert darin liegt.",
        "en": "The macro page provides the backdrop: inflation, growth, financial "
              "conditions, interest rates and equity markets, for the United States, the "
              "euro area, Japan and emerging markets. Click a tile, and you see its "
              "history, its distribution, and where today's reading falls."}),
    Scene("close", None, "", {"de": "", "en": ""}, {
        "de": "Als Nächstes ist die Portfoliooptimierung geplant. Der Code, die Methodik und "
              "die Dokumentation sind öffentlich auf GitHub. Schauen Sie hinein, und "
              "rechnen Sie nach.",
        "en": "Portfolio optimization is planned next. The code, the methodology and the "
              "documentation are public on GitHub. Take a look, and check the numbers for "
              "yourself."}),
]


# --- 1. the voice ---------------------------------------------------------

async def voice(scene: Scene, lang: str) -> tuple[Path, float, list[tuple[float, float, str]]]:
    """The line as a wav, its length, and its sentences with their times."""
    import edge_tts
    name, rate = VOICES[lang]
    text = scene.text[lang]
    stem = WORK / lang / f"vo-{scene.key}"
    wav, meta = stem.with_suffix(".wav"), stem.with_suffix(".json")
    if meta.exists():
        m = json.loads(meta.read_text("utf-8"))
        if m["text"] == text and m["voice"] == [name, rate]:
            return wav, m["seconds"], [tuple(c) for c in m["cues"]]
    cues, audio = [], b""
    async for part in edge_tts.Communicate(text, name, rate=rate,
                                           boundary="SentenceBoundary").stream():
        if part["type"] == "audio":
            audio += part["data"]
        elif part["type"] == "SentenceBoundary":
            start = part["offset"] / 1e7
            cues.append((start, start + part["duration"] / 1e7, part["text"]))
    stem.with_suffix(".mp3").write_bytes(audio)
    run([ffmpeg(), "-y", "-loglevel", "error", "-i", str(stem.with_suffix(".mp3")),
         "-ar", str(SAMPLE_RATE), "-ac", "1", str(wav)])
    with wave.open(str(wav)) as w:
        seconds = w.getnframes() / w.getframerate()
    meta.write_text(json.dumps({"text": text, "voice": [name, rate], "seconds": seconds,
                                "cues": cues}, ensure_ascii=False), "utf-8")
    return wav, seconds, cues


async def patiently(scene: Scene, lang: str, gate: asyncio.Semaphore):
    """`voice`, a few at a time: the service drops requests that come in a burst."""
    async with gate:
        for wait in (2, 6, 15):
            try:
                return await voice(scene, lang)
            except Exception as exc:
                print(f"  {lang} {scene.key}: voice failed ({exc}), again in {wait}s", flush=True)
                await asyncio.sleep(wait)
        return await voice(scene, lang)


# --- 2. the picture -------------------------------------------------------

HUES = ["#2F4D73", "#6B5B95", "#1F6F5C", "#A14E3A", "#B5892B",
        "#7D6134", "#8C3A5E", "#3E7A8C", "#5B7A3A"]

# The stage: a camera that transforms <body>, and an overlay hung off <html> so
# the camera does not move it. The page is never scrolled.
STAGE_JS = """
(() => {
  const css = document.createElement('style');
  css.textContent = `
    html { overflow: hidden !important; background: #F4F3F0; }
    body { transform-origin: 0 0; }
    [role=dialog] { zoom: 1.35; }
    .modebar { display: none !important; }
    #film { position: fixed; inset: 0; z-index: 2147483000; pointer-events: none;
            font-family: 'Segoe UI', Inter, system-ui, sans-serif; }
    #film .cap { position: absolute; left: 48px; bottom: 44px; padding: 17px 26px 18px 23px;
      background: rgba(37,56,84,.94); color: #fff; border-radius: 5px; border-left: 4px solid #B5892B;
      box-shadow: 0 10px 34px rgba(30,38,54,.26); opacity: 0; transform: translateY(14px);
      transition: opacity .6s ease, transform .7s cubic-bezier(.22,.61,.36,1); }
    #film .cap.on { opacity: 1; transform: none; }
    #film .k { font-size: 15px; letter-spacing: .13em; text-transform: uppercase; color: #C9D3E2; font-weight: 600; }
    #film .t { font-size: 28px; font-weight: 600; margin-top: 5px; letter-spacing: -.01em; }
    #film svg { position: absolute; left: 0; top: 0; width: 34px; height: 34px; opacity: 0;
      transform: translate(1100px, 980px); filter: drop-shadow(0 2px 4px rgba(0,0,0,.3));
      transition: transform 1.0s cubic-bezier(.45,.05,.25,1), opacity .3s; }
    #film .ring { position: absolute; width: 46px; height: 46px; margin: -23px 0 0 -23px; border-radius: 50%;
      border: 3px solid #B5892B; opacity: 0; }
    #film .ring.go { animation: filmring .6s ease-out; }
    @keyframes filmring { from { opacity: .9; transform: scale(.3) } to { opacity: 0; transform: scale(1.5) } }`;
  document.head.appendChild(css);
  const root = document.createElement('div');
  root.id = 'film';
  root.innerHTML = `<div class="cap"><div class="k"></div><div class="t"></div></div><div class="ring"></div>
    <svg viewBox="0 0 24 24"><path d="M5 2l14 11-6.4.9L9.4 20z" fill="#22304a" stroke="#fff" stroke-width="1.6"/></svg>`;
  document.documentElement.appendChild(root);

  const cam = { x: 0, y: 0, s: 1 };
  const visible = (e) => e.getClientRects().length > 0;
  const find = (q) => {
    if (q.startsWith('css:')) return [...document.querySelectorAll(q.slice(4))].find(visible);
    const h = [...document.querySelectorAll('h2,h1')].filter(visible)
      .find((e) => e.textContent.trim().toLowerCase().startsWith(q.toLowerCase()));
    return h && (h.closest('section') || h.parentElement);
  };
  window.film = {
    caption(k, t) { root.querySelector('.k').textContent = k; root.querySelector('.t').textContent = t;
      root.querySelector('.cap').classList.add('on'); },
    // Frame an element: fit it, or fill the width and keep its top when it is tall.
    look(q, max, secs, pad) {
      const e = q && find(q);
      if (q && !e) return false;
      if (!e) Object.assign(cam, { x: 0, y: 0, s: 1 });
      else {
        const r = e.getBoundingClientRect();
        const x = (r.left - cam.x) / cam.s, y = (r.top - cam.y) / cam.s, w = r.width / cam.s, h = r.height / cam.s;
        const s = Math.max(1, Math.min(max, 1920 / (w + 2 * pad), Math.max(1080 / (h + 2 * pad), 1.2)));
        let tx = 960 - (x + w / 2) * s;
        let ty = h * s > 1080 - 2 * pad ? (pad - y) * s : 540 - (y + h / 2) * s;
        tx = Math.min(0, Math.max(1920 - 1920 * s, tx));
        ty = Math.min(0, ty);
        Object.assign(cam, { x: tx, y: ty, s });
      }
      document.body.style.transition = `transform ${secs}s cubic-bezier(.5,.05,.2,1)`;
      document.body.style.transform = cam.s === 1 && !cam.x && !cam.y ? 'none'
        : `translate(${cam.x}px,${cam.y}px) scale(${cam.s})`;
      return true;
    },
    point(q) {
      const e = q.startsWith('css:') ? find(q)
        : [...document.querySelectorAll('button,a,[role=tab],[role=button]')].filter(visible)
            .find((b) => b.textContent.trim().startsWith(q));
      if (!e) return null;
      const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + Math.min(r.height / 2, 60);
      const c = root.querySelector('svg');
      c.style.opacity = 1; c.style.transform = `translate(${x - 6}px,${y - 3}px)`;
      return [x, y];
    },
    ring(x, y) { const g = root.querySelector('.ring'); g.style.left = x + 'px'; g.style.top = y + 'px';
      g.classList.remove('go'); void g.offsetWidth; g.classList.add('go'); },
    hidePointer() { root.querySelector('svg').style.opacity = 0; },
  };
})();
"""

# Blank every cell of the European and Japanese rows that carries, or gives away,
# a Barclays CAPE. Returns how many numbers it blanked, so a changed table stops
# the recording instead of leaking.
MASK_JS = """
(() => {
  let n = 0;
  for (const tr of document.querySelectorAll('tr')) {
    if (!/European vs US|Japanese vs US/.test(tr.textContent)) continue;
    const w = document.createTreeWalker(tr, NodeFilter.SHOW_TEXT);
    const cells = new Set();
    while (w.nextNode()) if (/CAPE|EY gap/.test(w.currentNode.data)) cells.add(w.currentNode.parentElement.closest('td'));
    for (const td of cells) { td.textContent = /CAPE/.test(td.textContent) ? 'CAPE (licensed)' : 'licensed'; n++; }
  }
  return n;
})()
"""

CARD = """<!doctype html><meta charset=utf-8><style>
*{margin:0;box-sizing:border-box}body{width:1920px;height:1080px;overflow:hidden;display:flex;flex-direction:column;
align-items:center;justify-content:center;text-align:center;font-family:'Segoe UI',Inter,sans-serif;color:#2F4D73;
background:linear-gradient(152deg,#F1F0ED,#E6E4E0 58%,#DBD9D4)}
.hues{display:flex;width:0;height:5px;margin-bottom:46px;animation:w 2.2s .2s cubic-bezier(.3,0,.1,1) forwards}
.hues i{flex:1}@keyframes w{to{width:620px}}
h1{font-size:98px;font-weight:600;letter-spacing:-.025em;line-height:1.05}p{font-size:33px;color:#5A6275;margin-top:26px;
max-width:1200px;line-height:1.4}.row{display:flex;gap:92px;margin-top:70px}.row b{display:block;font-size:66px;
font-weight:600}.row span{font-size:19px;letter-spacing:.12em;text-transform:uppercase;color:#6F7890}
.url{font-family:Consolas,monospace;font-size:32px;background:#fff;border:1px solid #D2CFC8;border-radius:6px;
padding:16px 30px;margin-top:56px}.small{font-size:20px;color:#7b8296;margin-top:44px}
h1,p,.row div,.url{opacity:0;transform:translateY(16px);animation:u .9s cubic-bezier(.22,.61,.36,1) forwards}
h1{animation-delay:.5s}p{animation-delay:1s}.row div,.url{animation-delay:1.6s}.row div:nth-child(2){animation-delay:1.85s}
.row div:nth-child(3){animation-delay:2.1s}.row div:nth-child(4){animation-delay:2.35s}
@keyframes u{to{opacity:1;transform:none}}</style><div class=hues>HUES</div>BODY"""


def card(key: str, lang: str, meta: dict) -> str:
    de = lang == "de"
    if key == "open":
        facts = [(str(meta["factors"]), "Faktoren" if de else "factors"),
                 (str(meta["years"]), "Jahre Historie" if de else "years of history"),
                 (str(meta["classes"]), "Anlageklassen" if de else "asset classes"),
                 (str(meta["views"]), "Relative-Value-Paare" if de else "relative-value pairs")]
        body = ("<h1>Factor Terminal</h1><p>"
                + ("Risiko, erwartete Renditen und relative Bewertung" if de
                   else "Risk, expected returns and relative value")
                + "</p><div class=row>"
                + "".join(f"<div><b>{v}</b><span>{k}</span></div>" for v, k in facts) + "</div>")
    else:
        body = (f"<h1>{'Rechnen Sie nach.' if de else 'Check the numbers.'}</h1><p>"
                + ("Code, Methodik und Dokumentation" if de else "Code, methodology and documentation")
                + "</p><div class=url>github.com/bastofferm/factor-terminal</div><p class=small>"
                + ("Forschungsprojekt. Keine Anlageberatung." if de
                   else "A research project. Not investment advice.") + "</p>")
    return CARD.replace("HUES", "".join(f'<i style="background:{h}"></i>' for h in HUES)).replace("BODY", body)


class Stage:
    """What a scene's choreography talks to. Times are shares of the spoken line."""

    def __init__(self, page, seconds: float):
        self.page, self.seconds, self.t0 = page, seconds, 0.0

    async def at(self, share: float) -> None:
        left = self.t0 + LEAD + share * self.seconds - time.time()
        if left > 0:
            await asyncio.sleep(left)

    async def look(self, q: str | None, zoom: float = 1.7, secs: float = 1.8, pad: int = 28) -> None:
        if not await self.page.evaluate("a => window.film.look(...a)", [q, zoom, secs, pad]):
            raise RuntimeError(f"nothing on the page to look at: {q}")

    async def click(self, q: str) -> None:
        at = await self.page.evaluate("q => window.film.point(q)", q)
        if not at:
            raise RuntimeError(f"nothing to click: {q}")
        await asyncio.sleep(1.1)
        await self.page.evaluate("p => window.film.ring(...p)", at)
        await self.page.mouse.click(*at)
        await asyncio.sleep(0.5)
        await self.page.evaluate("window.film.hidePointer()")


async def act(key: str, s: Stage) -> None:
    """One scene's choreography. A missing target fails the scene, loudly."""
    if key == "home":
        await s.look("css:main", 1.2, secs=6)
    elif key == "ops":
        await s.at(.12); await s.look("Daily refresh", 1.7)
        await s.at(.60); await s.look("Freshness by layer", 1.7)
    elif key == "factors":
        await s.at(.20); await s.look("Underlying data", 1.45)
        await s.at(.42); await s.look("Rolling volatility", 1.7)
        await s.at(.54); await s.look("Return distribution", 1.7)
        await s.at(.66); await s.look(None, secs=1.2)
        await s.at(.74); await s.click("What is this factor?")
    elif key == "raw":
        await s.at(.10); await s.look("css:main section:has(.js-plotly-plot)", 1.5)
    elif key == "matrix":
        await s.at(.15); await s.look("Correlation matrix", 1.6)
        await s.at(.42); await s.look("The blocks on their own", 1.6)
        await s.at(.66); await s.look("Risk budget by block", 1.6)
    elif key == "loadings":
        await s.at(.10); await s.look("Model agent", 1.5)
        await s.at(.72); await s.look("Rolling factor loadings", 1.5)
    elif key == "risk":
        await s.at(.22); await s.look("Predicted versus realised volatility", 1.7)
        await s.at(.64); await s.look("What the tests say", 1.55)
    elif key == "portfolio":
        await s.at(.10); await s.look("Predicted versus realised volatility", 1.6)
        await s.at(.52); await s.look("Risk by factor block", 1.6)
        await s.at(.76); await s.look("Risk by holding", 1.5)
    elif key == "returns":
        await s.at(.16); await s.look("Ten-year expected returns", 1.4)
        await s.at(.72); await s.look("The numbers and where", 1.4)
    elif key == "track":
        await s.at(.10); await s.look("US: the building-block forecast", 1.5)
    elif key == "relative":
        await s.at(.10); await s.look("Scorecard", 1.4)
        await s.at(.64); await s.look("Summary", 1.4)
    elif key == "macro":
        await s.at(.06); await s.look("United States since", 1.3)
        await s.at(.42); await s.look(None, secs=1.3)
        await s.at(.60); await s.click("css:button[aria-haspopup='dialog']")


async def record(browser, scene: Scene, lang: str, seconds: float, n: str, meta: dict) -> Path:
    length = LEAD + seconds + TAIL + FADE
    out = WORK / lang / f"pic-{scene.key}.mp4"
    frames = WORK / lang / f"frames-{scene.key}"
    shutil.rmtree(frames, ignore_errors=True)
    frames.mkdir(parents=True)
    ctx = await browser.new_context(viewport={"width": W, "height": H}, locale="en-GB")
    page = await ctx.new_page()
    if scene.path is None:
        await page.goto("about:blank")
    else:
        await page.goto(BASE + scene.path, wait_until="networkidle", timeout=90_000)
        await page.wait_for_function(
            "!document.querySelector('main .animate-pulse')", timeout=45_000)
        await page.wait_for_timeout(2500)
        if scene.key == "relative" and await page.evaluate(MASK_JS) < 4:
            raise RuntimeError("the licensed CAPE cells were not found to mask")
        if scene.key == "portfolio":        # runs live only an hour, so make one
            await page.click("button.btn.ml-auto:visible", timeout=15_000)
            await page.locator("h2:visible", has_text="Risk by holding").wait_for(timeout=180_000)
            await page.wait_for_timeout(2500)
        await page.mouse.move(2, H - 2)     # no tooltip left hanging
        await page.evaluate(STAGE_JS)

    cdp = await ctx.new_cdp_session(page)
    stamps: list[float] = []

    def on_frame(e: dict) -> None:
        (frames / f"{len(stamps):05d}.jpg").write_bytes(base64.b64decode(e["data"]))
        stamps.append(e["metadata"]["timestamp"])
        asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]}))

    cdp.on("Page.screencastFrame", on_frame)
    stage = Stage(page, seconds)
    if scene.path is None:
        await page.set_content(card(scene.key, lang, meta))
    await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 93, "maxWidth": W,
                                            "maxHeight": H, "everyNthFrame": 2})
    stage.t0 = time.time()
    if scene.path is not None:
        await page.evaluate("a => window.film.caption(...a)", [f"{n} · {scene.label}", scene.title[lang]])
        await act(scene.key, stage)
    await asyncio.sleep(max(0.0, stage.t0 + length - time.time()))
    await cdp.send("Page.stopScreencast")
    await asyncio.sleep(.2)
    await ctx.close()

    # Frames only arrive when something changes, so each is held until the next.
    rows = []
    begins = [0.0] + [max(0.0, t - stage.t0) for t in stamps[1:]] + [length]
    for i in range(len(stamps)):
        rows.append(f"file '{frames.name}/{i:05d}.jpg'\nduration {max(begins[i + 1] - begins[i], 0.001):.4f}")
    rows.append(f"file '{frames.name}/{len(stamps) - 1:05d}.jpg'")
    listing = WORK / lang / f"frames-{scene.key}.txt"
    listing.write_text("\n".join(rows), "utf-8")
    await asyncio.to_thread(run, [
        ffmpeg(), "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
        "-vf", f"fps={FPS},scale={W}:{H}:out_range=tv:out_color_matrix=bt709,tpad=stop_mode=clone:stop_duration=2,format=yuv420p",
        "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", str(out)])
    shutil.rmtree(frames)
    print(f"  {lang} {scene.key:10s} {length:5.1f}s  {len(stamps)} frames", flush=True)
    return out


async def read_meta(browser) -> dict:
    """The title card's figures, from the running app rather than typed in."""
    import re
    page = await browser.new_page()
    o = await (await page.request.get("http://127.0.0.1:8100/api/meta/overview")).json()
    h = await (await page.request.get("http://127.0.0.1:8100/api/health")).json()
    await page.goto(BASE + "/factor-risk", wait_until="networkidle")
    years = re.search(r"([\d.]+) years\s+of daily history", await page.inner_text("main"))
    await page.close()
    return {"factors": h["active_factors"], "years": int(float(years.group(1))),
            "classes": len(o["forecast"]["classes"]), "views": len(o["relative_value"]["views"])}


# --- 3. the music ---------------------------------------------------------

def compose(seconds: float) -> Path:
    """A slow piano over strings, in stereo, in a hall.

    Sixty beats a minute, eight bars of extended chords in D that never land
    hard. Notes are struck a little off the grid and at uneven weight, from a
    fixed seed, so it neither ticks like a sequencer nor changes between runs.
    """
    from scipy.signal import butter, fftconvolve, sosfilt
    sr, rng = SAMPLE_RATE, np.random.default_rng(7)
    bar = 4.0
    n = int((seconds + 6) * sr)
    dry = np.zeros((2, n))

    def hz(m: float) -> float:
        return 440.0 * 2 ** ((m - 69) / 12)

    def put(sig: np.ndarray, at: float, pan: float) -> None:
        i = int(max(at, 0) * sr)
        k = min(len(sig), n - i)
        if k > 0:
            dry[0, i:i + k] += sig[:k] * math.cos(pan * math.pi / 2)
            dry[1, i:i + k] += sig[:k] * math.sin(pan * math.pi / 2)

    def piano(m: int, at: float, vel: float) -> None:
        # Slightly stretched partials, the high ones dying first: a felt piano.
        f, t = hz(m), np.arange(int(5.5 * sr)) / sr
        sig = np.zeros_like(t)
        for k in range(1, 9):
            fk = f * k * math.sqrt(1 + 0.0004 * k * k)
            if fk > 6000:
                break
            decay = (3.2 * (60 / m) ** 1.5) / (1 + 0.55 * (k - 1))
            sig += (vel ** (0.4 * k)) / k ** 1.35 * np.sin(2 * np.pi * fk * t + rng.uniform(0, 6.28)) * np.exp(-t / decay)
        sig *= np.minimum(1, t / 0.009) * np.minimum(1, (5.5 - t) / 0.6)
        put(sig * vel * 0.16, at + rng.normal(0, 0.012), 0.35 + (m - 50) / 90)

    def strings(m: int, at: float, length: float, gain: float, pan: float) -> None:
        t = np.arange(int((length + 2.2) * sr)) / sr
        sig = np.zeros_like(t)
        for cents in (-6, 0, 5):
            f = hz(m) * 2 ** (cents / 1200)
            phase = 2 * np.pi * f * t + 0.12 * np.sin(2 * np.pi * 4.6 * t + rng.uniform(0, 6))
            for k in range(1, 7):
                sig += np.sin(k * phase + rng.uniform(0, 6.28)) / k ** 1.7
        env = np.clip(t / 1.9, 0, 1) * np.clip((length + 2.2 - t) / 2.2, 0, 1)
        put(sig * np.sin(env * np.pi / 2) ** 2 * gain, at, pan)

    # bass, chord, and the notes the right hand picks from
    prog = [
        (38, [54, 57, 61, 64], [69, 73, 76, 78]),   # Dmaj9
        (35, [54, 57, 61, 62], [69, 73, 74, 78]),   # Bm9
        (31, [54, 57, 59, 62], [69, 71, 74, 78]),   # Gmaj9
        (33, [55, 59, 62, 64], [67, 71, 74, 76]),   # A13sus
        (30, [57, 61, 64, 66], [69, 73, 76, 81]),   # F#m7
        (35, [54, 57, 61, 62], [69, 74, 76, 78]),   # Bm11
        (28, [55, 59, 62, 66], [67, 71, 74, 78]),   # Em9
        (33, [55, 57, 62, 64], [69, 71, 74, 76]),   # A9sus
    ]
    patterns = [[0, 1.5, 2.5], [0.5, 2, 3], [0, 2], [1, 1.5, 3], [0.5, 2.5]]
    for b in range(int(seconds / bar) + 1):
        bass, chord, top = prog[b % 8]
        at = b * bar
        piano(bass, at, 0.62)
        piano(bass + 12, at + 2, 0.34)
        for i, m in enumerate(chord):
            piano(m, at + 0.05 * i, 0.40 + rng.uniform(-.05, .05))
            strings(m, at - 0.6, bar, 0.0085, (0.15, 0.4, 0.62, 0.86)[i])
        strings(bass + 12, at - 0.6, bar, 0.012, 0.5)
        if b >= 2:
            for beat in patterns[int(rng.integers(len(patterns)))]:
                piano(int(rng.choice(top)), at + beat, 0.42 + rng.uniform(-.08, .1))

    # The hall: two seconds of decaying noise, a different one in each ear.
    t = np.arange(int(2.6 * sr)) / sr
    sos = butter(2, [180, 4200], "bandpass", fs=sr, output="sos")
    wet = []
    for ch in range(2):
        ir = sosfilt(sos, rng.normal(size=len(t))) * np.exp(-t / 0.62)
        ir[:int(.018 * sr)] = 0
        wet.append(fftconvolve(dry[ch], ir / np.sqrt(np.sum(ir ** 2)))[:n])
    mix = 0.74 * dry + 0.34 * np.array(wet)
    mix = sosfilt(butter(2, [38, 7500], "bandpass", fs=sr, output="sos"), mix, axis=1)[:, :int(seconds * sr)]
    mix[:, :int(1.2 * sr)] *= np.linspace(0, 1, int(1.2 * sr))
    mix[:, -int(3.5 * sr):] *= np.linspace(1, 0, int(3.5 * sr)) ** 1.5
    mix *= 0.7 / np.max(np.abs(mix))
    dest = WORK / f"music-{seconds:.0f}.wav"
    with wave.open(str(dest), "w") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((mix.T * 32767).astype("<i2").tobytes())
    return dest


# --- 4. the cut -----------------------------------------------------------

def stamp(t: float) -> str:
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"


def cut(lang: str, voiced: dict, crf: int) -> None:
    keys = [s.key for s in SCENES]
    starts, t = [], 0.0
    for k in keys:
        starts.append(t)
        t += LEAD + voiced[k][1] + TAIL
    total = t + FADE

    args = [ffmpeg(), "-y", "-loglevel", "error"]
    for k in keys:
        args += ["-i", str(WORK / lang / f"pic-{k}.mp4")]
    for k in keys:
        args += ["-i", str(voiced[k][0])]
    args += ["-i", str(compose(total))]
    n = len(keys)
    f, last = [], "0:v"
    for i in range(1, n):
        f.append(f"[{last}][{i}:v]xfade=transition=fade:duration={FADE}:offset={starts[i]:.3f}[x{i}]")
        last = f"x{i}"
    f.append(f"[{last}]fade=t=out:st={total - 1:.3f}:d=1[v]")
    for i in range(n):
        ms = int((starts[i] + LEAD) * 1000)
        f.append(f"[{n + i}:a]adelay={ms}[a{i}]")
    f.append("".join(f"[a{i}]" for i in range(n))
             + f"amix=inputs={n}:normalize=0:duration=longest,highpass=f=80,"
               f"loudnorm=I=-17:TP=-2:LRA=9,aresample={SAMPLE_RATE},apad,atrim=0:{total:.3f},asplit=2[key][vox]")
    f.append(f"[{2 * n}:a]volume=0.62[bed];[bed][key]sidechaincompress=threshold=0.02:ratio=5:"
             "attack=120:release=900[duck]")
    f.append("[vox]pan=stereo|c0=c0|c1=c0[vs];[duck][vs]amix=inputs=2:normalize=0:duration=first,"
             "alimiter=limit=0.92:level=false[a]")
    MEDIA.mkdir(parents=True, exist_ok=True)
    dest = MEDIA / f"factor-terminal-{lang}.mp4"
    run(args + ["-filter_complex", ";".join(f), "-map", "[v]", "-map", "[a]", "-t", f"{total:.3f}",
                "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                "-movflags", "+faststart", "-c:a", "aac", "-b:a", "160k", str(dest)])

    vtt, chapters = ["WEBVTT\n"], []
    for i, s in enumerate(SCENES):
        chapters.append({"t": round(starts[i], 1), "key": s.key, "label": s.label, "title": s.title[lang]})
        cues = voiced[s.key][2]
        for j, (a, b, text) in enumerate(cues):
            if j + 1 < len(cues):
                b = min(b, cues[j + 1][0])      # the service's times overlap a little
            vtt.append(f"{stamp(starts[i] + LEAD + a)} --> {stamp(starts[i] + LEAD + b)}\n{text}\n")
    (MEDIA / f"captions-{lang}.vtt").write_text("\n".join(vtt), "utf-8")
    (MEDIA / f"chapters-{lang}.json").write_text(json.dumps(chapters, ensure_ascii=False, indent=1), "utf-8")
    run([ffmpeg(), "-y", "-loglevel", "error", "-ss", "6", "-i", str(dest), "-frames:v", "1",
         "-q:v", "3", str(MEDIA / f"poster-{lang}.jpg")])
    print(f"  {dest}  {total:.0f}s  {dest.stat().st_size / 1e6:.1f} MB", flush=True)


def publish() -> int:
    """Push site/ to gh-pages as one parentless commit, without touching the checkout."""
    import os
    import subprocess
    index = (WORK / "publish.index").resolve()
    index.parent.mkdir(parents=True, exist_ok=True)
    index.unlink(missing_ok=True)
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}

    def git(*a: str) -> str:
        return subprocess.run(["git", *a], env=env, check=True, capture_output=True, text=True).stdout.strip()
    files = [SITE / "index.html", SITE / ".nojekyll", *sorted(MEDIA.iterdir())]
    if not (MEDIA / "factor-terminal-de.mp4").exists() or not (MEDIA / "factor-terminal-en.mp4").exists():
        print("site/media is incomplete: build both languages first")
        return 1
    for f in files:
        blob = git("hash-object", "-w", str(f))
        git("update-index", "--add", "--cacheinfo", f"100644,{blob},{f.relative_to(SITE).as_posix()}")
    commit = git("commit-tree", git("write-tree"), "-m", "Publish the project site")
    git("push", "--force", "origin", f"{commit}:refs/heads/gh-pages")
    print(f"  pushed {commit[:9]} to gh-pages ({len(files)} files)")
    return 0


async def main() -> int:
    ap = argparse.ArgumentParser(description="The narrated film for the GitHub Pages site")
    ap.add_argument("--lang", nargs="+", choices=sorted(VOICES), default=sorted(VOICES))
    ap.add_argument("--only", nargs="+", metavar="SCENE", help="re-record only these scenes")
    ap.add_argument("--jobs", type=int, default=4, help="scenes recorded at once")
    ap.add_argument("--crf", type=int, default=22)
    ap.add_argument("--no-cut", action="store_true", help="record, but do not assemble")
    ap.add_argument("--publish", action="store_true", help="push the built site to gh-pages, build nothing")
    args = ap.parse_args()
    if args.publish:
        return publish()

    for lang in args.lang:
        (WORK / lang).mkdir(parents=True, exist_ok=True)
    voiced, speaking = {}, asyncio.Semaphore(3)
    for lang in args.lang:
        got = await asyncio.gather(*(patiently(s, lang, speaking) for s in SCENES))
        voiced[lang] = {s.key: g for s, g in zip(SCENES, got)}
        print(f"  {lang} narration {sum(g[1] for g in got):.0f}s", flush=True)

    todo = [(s, lang) for lang in args.lang for s in SCENES if not args.only or s.key in args.only]
    failed = []
    if todo:
        from playwright.async_api import async_playwright
        gate = asyncio.Semaphore(args.jobs)
        paged = [s.key for s in SCENES if s.path]
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chromium")
            meta = await read_meta(browser)

            async def one(s: Scene, lang: str) -> None:
                n = f"{paged.index(s.key) + 1:02d}" if s.path else ""
                async with gate:
                    try:
                        await record(browser, s, lang, voiced[lang][s.key][1], n, meta)
                    except Exception as exc:
                        failed.append(f"{lang} {s.key}: {exc}")
            await asyncio.gather(*(one(s, lang) for s, lang in todo))
            await browser.close()
    if failed:
        print("\n".join(["scenes that failed:", *failed]))
        return 1
    if not args.no_cut:
        await asyncio.gather(*(asyncio.to_thread(cut, lang, voiced[lang], args.crf) for lang in args.lang))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
