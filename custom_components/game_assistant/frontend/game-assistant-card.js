/*
 * Game Assistant – Dashboard-Karte
 * custom:game-assistant-card  { station: <id>, modus: bedienung | anzeige }
 *
 * Der Server ist die einzige Wahrheit: die Karte zeigt nur an und schickt Befehle.
 * Bewusst ohne Build-Schritt und ohne sehr neue JS/CSS-Funktionen (ältere WebViews):
 * kein ?. / ??, kein Object-Spread, kein CSS gap bei Flexbox, kein clamp(), kein aspect-ratio.
 */
(function () {
  "use strict";

  var KARTEN_VERSION = "0.1.0";
  // Felder im Uhrzeigersinn, 20 oben
  var REIHENFOLGE = [20, 1, 18, 4, 13, 6, 10, 15, 2, 17, 3, 19, 7, 16, 8, 11, 14, 9, 12, 5];
  // Radien der Anzeige (verbreiterte Ringe), Einheit: viewBox
  var R = { bull: 9, b25: 18, tripelInnen: 44, tripelAussen: 59, doppelInnen: 73, doppelAussen: 90, zahlen: 101 };
  // Echte Maße in mm (Radius) -> Anzeige, für Positionen aus der Kamera
  var ECHT = [[0, 0], [6.35, R.bull], [15.9, R.b25], [99, R.tripelInnen], [107, R.tripelAussen], [162, R.doppelInnen], [170, R.doppelAussen], [225, R.zahlen]];
  var BEFEHL_OHNE_REVISION = { ereignis: true };
  var WARTESCHLANGE_TYPEN = { punkt: true, wurf: true, aufnahme_beenden: true, seiten_tauschen: true };

  function esc(s) {
    return String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function neueId() {
    var c = window.crypto;
    if (c && c.getRandomValues) {
      var a = new Uint32Array(3);
      c.getRandomValues(a);
      return a[0].toString(36) + a[1].toString(36) + a[2].toString(36);
    }
    return Date.now().toString(36) + Math.random().toString(36).slice(2);
  }

  function zweistellig(n) {
    return n < 10 ? "0" + n : "" + n;
  }

  function datum(ts) {
    if (!ts) return "";
    var d = new Date(ts * 1000);
    return zweistellig(d.getDate()) + "." + zweistellig(d.getMonth() + 1) + "." + d.getFullYear() + " " + zweistellig(d.getHours()) + ":" + zweistellig(d.getMinutes());
  }

  function uhrzeit(ts) {
    var d = new Date(ts * 1000);
    return zweistellig(d.getHours()) + ":" + zweistellig(d.getMinutes()) + ":" + zweistellig(d.getSeconds());
  }

  function dartText(feld, faktor) {
    if (!feld || !faktor) return "0";
    if (feld === 25) return faktor === 2 ? "Bull" : "25";
    return (faktor === 3 ? "T" : faktor === 2 ? "D" : "") + feld;
  }

  function polar(r, winkel) {
    var a = (winkel * Math.PI) / 180;
    return [r * Math.sin(a), -r * Math.cos(a)];
  }

  function bogen(r1, r2, a1, a2) {
    var p1 = polar(r2, a1), p2 = polar(r2, a2), p3 = polar(r1, a2), p4 = polar(r1, a1);
    var f = function (p) { return p[0].toFixed(2) + " " + p[1].toFixed(2); };
    if (r1 <= 0) {
      return "M0 0 L" + f(p1) + " A" + r2 + " " + r2 + " 0 0 1 " + f(p2) + " Z";
    }
    return "M" + f(p1) + " A" + r2 + " " + r2 + " 0 0 1 " + f(p2) + " L" + f(p3) + " A" + r1 + " " + r1 + " 0 0 0 " + f(p4) + " Z";
  }

  // Treffer aus Anzeigekoordinaten (viewBox) bestimmen
  function treffer(x, y) {
    var r = Math.sqrt(x * x + y * y);
    var winkel = (Math.atan2(x, -y) * 180) / Math.PI;
    if (winkel < 0) winkel += 360;
    var idx = Math.floor(((winkel + 9) % 360) / 18);
    var zahl = REIHENFOLGE[idx];
    if (r < R.bull) return { feld: 25, faktor: 2, idx: -1, ring: "bull" };
    if (r < R.b25) return { feld: 25, faktor: 1, idx: -1, ring: "b25" };
    if (r < R.tripelInnen) return { feld: zahl, faktor: 1, idx: idx, ring: "innen" };
    if (r < R.tripelAussen) return { feld: zahl, faktor: 3, idx: idx, ring: "tripel" };
    if (r < R.doppelInnen) return { feld: zahl, faktor: 1, idx: idx, ring: "aussen" };
    if (r < R.doppelAussen) return { feld: zahl, faktor: 2, idx: idx, ring: "doppel" };
    return { feld: 0, faktor: 0, idx: -1, ring: "daneben" };
  }

  function trefferPfad(t) {
    if (t.ring === "bull") return bogen(0, R.bull, 0, 359.99);
    if (t.ring === "b25") return bogen(R.bull, R.b25, 0, 359.99);
    if (t.ring === "daneben") return "";
    var a1 = t.idx * 18 - 9, a2 = t.idx * 18 + 9;
    var ringe = { innen: [R.b25, R.tripelInnen], tripel: [R.tripelInnen, R.tripelAussen], aussen: [R.tripelAussen, R.doppelInnen], doppel: [R.doppelInnen, R.doppelAussen] };
    var rr = ringe[t.ring];
    return bogen(rr[0], rr[1], a1, a2);
  }

  function echtZuAnzeige(mm) {
    for (var i = 1; i < ECHT.length; i++) {
      if (mm <= ECHT[i][0]) {
        var a = ECHT[i - 1], b = ECHT[i];
        return a[1] + ((mm - a[0]) / (b[0] - a[0])) * (b[1] - a[1]);
      }
    }
    return R.zahlen + (mm - 225) * 0.2;
  }

  // Mittelpunkt eines Felds, falls keine Position bekannt ist
  function feldMitte(feld, faktor, nr) {
    if (!feld || !faktor) return polar(R.zahlen + 2, 200 + nr * 20);
    if (feld === 25) return faktor === 2 ? polar(3 + nr * 2, nr * 120) : polar((R.bull + R.b25) / 2, nr * 120);
    var idx = REIHENFOLGE.indexOf(feld);
    var r = faktor === 3 ? (R.tripelInnen + R.tripelAussen) / 2 : faktor === 2 ? (R.doppelInnen + R.doppelAussen) / 2 : (R.tripelAussen + R.doppelInnen) / 2;
    return polar(r, idx * 18 + (nr - 1) * 4);
  }

  function scheibeSvg() {
    var teile = [];
    teile.push('<circle cx="0" cy="0" r="' + (R.zahlen + 4) + '" class="sb-rand"/>');
    for (var i = 0; i < 20; i++) {
      var a1 = i * 18 - 9, a2 = i * 18 + 9;
      var dunkel = i % 2 === 0;
      var single = dunkel ? "sb-dunkel" : "sb-hell";
      var ring = dunkel ? "sb-rot" : "sb-gruen";
      teile.push('<path d="' + bogen(R.b25, R.tripelInnen, a1, a2) + '" class="' + single + '"/>');
      teile.push('<path d="' + bogen(R.tripelInnen, R.tripelAussen, a1, a2) + '" class="' + ring + '"/>');
      teile.push('<path d="' + bogen(R.tripelAussen, R.doppelInnen, a1, a2) + '" class="' + single + '"/>');
      teile.push('<path d="' + bogen(R.doppelInnen, R.doppelAussen, a1, a2) + '" class="' + ring + '"/>');
      var p = polar((R.doppelAussen + R.zahlen) / 2 + 1, i * 18);
      teile.push('<text x="' + p[0].toFixed(1) + '" y="' + p[1].toFixed(1) + '" class="sb-zahl">' + REIHENFOLGE[i] + "</text>");
    }
    teile.push('<circle cx="0" cy="0" r="' + R.b25 + '" class="sb-gruen"/>');
    teile.push('<circle cx="0" cy="0" r="' + R.bull + '" class="sb-rot"/>');
    return teile.join("");
  }
  var SCHEIBE = scheibeSvg();

  var STIL = [
    ":host{display:block}",
    ".karte{position:relative;font-family:var(--paper-font-body1_-_font-family,var(--primary-font-family,inherit));color:var(--primary-text-color);background:var(--ha-card-background,var(--card-background-color,#fff));border-radius:var(--ha-card-border-radius,12px);box-shadow:var(--ha-card-box-shadow,none);border:var(--ha-card-border-width,1px) solid var(--ha-card-border-color,var(--divider-color,#e0e0e0));overflow:hidden;-webkit-user-select:none;user-select:none;-webkit-tap-highlight-color:transparent}",
    "button{font:inherit;color:inherit;cursor:pointer;-webkit-tap-highlight-color:transparent}",
    ".kopf{display:flex;align-items:center;flex-wrap:wrap;padding:4px 8px;border-bottom:1px solid var(--divider-color,#ddd)}",
    ".kopf .titel{font-weight:600;font-size:18px;margin-right:auto;padding:8px 4px}",
    ".nav{min-height:48px;min-width:48px;padding:0 12px;margin:2px;border:none;background:none;border-radius:8px;font-size:15px;color:var(--secondary-text-color)}",
    ".nav.aktiv{color:var(--primary-color);background:rgba(127,127,127,.12);font-weight:600}",
    ".inhalt{padding:12px}",
    ".knopf{min-height:48px;min-width:48px;padding:0 16px;margin:4px;border-radius:10px;border:1px solid var(--divider-color,#ccc);background:var(--secondary-background-color,#f3f3f3);font-size:16px}",
    ".knopf.primaer{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}",
    ".knopf.gefahr{color:var(--error-color,#c62828);border-color:var(--error-color,#c62828);background:none}",
    ".knopf.aus{opacity:.4;pointer-events:none}",
    ".knopf.gesperrt{opacity:.4}",
    ".knopf.klein{min-height:48px;font-size:14px;padding:0 10px}",
    ".knopf.gewaehlt{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}",
    ".zeile{display:flex;flex-wrap:wrap;align-items:center;margin:4px -4px}",
    ".abschnitt{margin:8px 0 16px}",
    ".abschnitt h3{margin:8px 0;font-size:16px;color:var(--secondary-text-color);font-weight:600}",
    ".hinweis{color:var(--secondary-text-color);font-size:14px;margin:4px 0}",
    "select,input{font:inherit;font-size:16px;min-height:48px;padding:0 10px;margin:4px;border-radius:8px;border:1px solid var(--divider-color,#ccc);background:var(--card-background-color,#fff);color:var(--primary-text-color);box-sizing:border-box}",
    "input.zahl{width:72px;text-align:center}",
    ".chip{display:inline-block;min-height:44px;line-height:44px;padding:0 14px;margin:4px;border-radius:22px;border:1px solid var(--divider-color,#ccc);background:none;font-size:15px}",
    ".chip.gewaehlt{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}",
    ".banner{padding:10px 12px;font-size:15px}",
    ".banner.fehler{background:var(--error-color,#c62828);color:#fff}",
    ".banner.info{background:rgba(127,127,127,.15)}",
    ".toast{position:absolute;left:12px;right:12px;bottom:12px;padding:12px 16px;border-radius:10px;background:#323232;color:#fff;font-size:15px;z-index:30;text-align:center}",
    ".dialog-hg{position:absolute;left:0;top:0;right:0;bottom:0;background:rgba(0,0,0,.45);z-index:20;display:flex;align-items:center;justify-content:center;padding:12px}",
    ".dialog{background:var(--card-background-color,#fff);color:var(--primary-text-color);border-radius:14px;padding:16px;max-width:560px;width:100%;max-height:100%;overflow:auto;box-sizing:border-box}",
    ".dialog h2{margin:0 0 12px;font-size:20px}",
    ".liste{margin:0;padding:0;list-style:none}",
    ".liste li{display:flex;align-items:center;flex-wrap:wrap;border-bottom:1px solid var(--divider-color,#ddd);padding:4px 0;min-height:48px}",
    ".liste li .haupt{flex:1 1 auto;padding:4px}",
    ".klein-text{font-size:13px;color:var(--secondary-text-color)}",
    ".marke{display:inline-block;margin-left:6px;padding:1px 8px;border-radius:10px;font-size:12px;background:var(--secondary-background-color);color:var(--secondary-text-color);border:1px solid var(--divider-color)}",
    ".schalter{display:flex;align-items:center;min-height:48px;margin:8px 0;cursor:pointer}",
    ".schalter input{width:24px;height:24px;margin:0 10px 0 0}",
    "table{border-collapse:collapse;width:100%;font-size:14px}",
    "th,td{padding:6px 4px;text-align:center;border-bottom:1px solid var(--divider-color,#ddd)}",
    "th:nth-child(2),td:nth-child(2){text-align:left}",
    ".tabellen-wrap{overflow-x:auto}",
    /* Tischtennis */
    ".tt{display:flex;flex-direction:column;overflow:hidden}",
    ".saetze{display:flex;flex-wrap:wrap;align-items:center;padding:4px 8px;min-height:52px}",
    ".satzchip{min-height:44px;padding:0 12px;margin:3px;border-radius:8px;border:1px solid var(--divider-color,#ccc);background:none;font-size:16px}",
    ".satzchip.laufend{border-style:dashed;color:var(--secondary-text-color)}",
    ".haelften{display:flex;flex:1 1 auto;min-height:0;overflow:hidden}",
    ".haelfte{flex:1 1 50%;display:flex;flex-direction:column;align-items:center;justify-content:center;position:relative;border:none;margin:0;padding:8px;background:rgba(127,127,127,.07);text-align:center;overflow:hidden;touch-action:manipulation}",
    ".haelfte+.haelfte{border-left:2px solid var(--divider-color,#ccc)}",
    ".haelfte.druck{background:rgba(127,127,127,.28)}",
    ".haelfte .name{font-size:22px;font-weight:600;line-height:1.2;max-width:100%;word-wrap:break-word}",
    ".haelfte .spielername{display:inline-block;margin:2px 4px;font-size:17px;line-height:1.5;padding:0 6px;border-radius:6px}",
    ".haelfte .spielername.auf{background:var(--primary-color);color:var(--text-primary-color,#fff)}",
    ".haelfte .spielername.rueck{outline:2px solid var(--primary-color)}",
    ".haelfte .punkte{font-weight:700;line-height:1;margin:4px 0;font-variant-numeric:tabular-nums}",
    ".haelfte .satzstand{font-size:18px;color:var(--secondary-text-color)}",
    ".haelfte .auf-marke{margin-top:8px;font-size:17px;padding:4px 12px;border-radius:16px;background:var(--primary-color);color:var(--text-primary-color,#fff)}",
    ".haelfte .auf-marke.leer{visibility:hidden}",
    ".haelfte .wartend{position:absolute;top:8px;right:10px;font-size:18px;color:var(--primary-color);font-weight:700}",
    ".haelfte.sieger{background:rgba(76,175,80,.18)}",
    ".leiste{display:flex;flex-wrap:wrap;align-items:center;padding:8px;border-top:1px solid var(--divider-color,#ddd)}",
    ".leiste .platz{flex:1 1 auto;min-width:16px}",
    ".entschieden{padding:10px 12px;display:flex;flex-wrap:wrap;align-items:center;background:rgba(76,175,80,.18)}",
    ".entschieden .text{flex:1 1 auto;font-size:16px;font-weight:600;margin-right:8px}",
    /* Dart */
    ".dart{display:flex;flex-wrap:wrap}",
    ".dart .links{flex:1 1 340px;min-width:0;padding:8px}",
    ".dart .rechts{flex:1 1 340px;min-width:0;padding:8px;display:flex;flex-direction:column;align-items:center}",
    ".dspieler{display:flex;align-items:center;padding:6px 8px;border-radius:10px;margin-bottom:4px;border:2px solid transparent}",
    ".dspieler.am-zug{border-color:var(--primary-color);background:rgba(127,127,127,.1)}",
    ".dspieler .name{flex:1 1 auto;font-size:18px;font-weight:600}",
    ".dspieler .rest{font-size:34px;font-weight:700;min-width:84px;text-align:right;font-variant-numeric:tabular-nums}",
    ".dspieler .werte{font-size:13px;color:var(--secondary-text-color);text-align:right;margin-left:10px;min-width:92px}",
    ".aufnahme{display:flex;align-items:center;margin:8px 0}",
    ".dslot{flex:1 1 0;min-height:56px;margin:0 3px;border-radius:10px;border:2px dashed var(--divider-color,#ccc);background:none;font-size:22px;font-weight:700;position:relative}",
    ".dslot.voll{border-style:solid}",
    ".dslot.korr{border-color:var(--error-color,#c62828);color:var(--error-color,#c62828)}",
    ".dslot .quelle,.vdart .quelle{position:absolute;top:2px;right:5px;font-size:11px;font-weight:600;color:var(--secondary-text-color)}",
    ".asumme{font-size:26px;font-weight:700;min-width:70px;text-align:center}",
    ".brett{position:relative;width:100%;max-width:560px}",
    ".brett svg{display:block;width:100%;height:auto;touch-action:none}",
    ".sb-rand{fill:#222}.sb-dunkel{fill:#1d1d1d}.sb-hell{fill:#efdfbf}.sb-rot{fill:#d32f2f}.sb-gruen{fill:#2e7d32}",
    ".sb-zahl{fill:#fff;font-size:8px;font-weight:700;text-anchor:middle;dominant-baseline:central}",
    ".sb-hl{fill:rgba(255,235,59,.75);stroke:#fff;stroke-width:1}",
    ".sb-marke circle{fill:#03a9f4;stroke:#fff;stroke-width:1}",
    ".sb-marke text{fill:#fff;font-size:6px;font-weight:700;text-anchor:middle;dominant-baseline:central}",
    ".finger{position:absolute;pointer-events:none;background:#000;color:#fff;font-size:28px;font-weight:700;padding:6px 14px;border-radius:12px;transform:translate(-50%,-100%);white-space:nowrap;z-index:5}",
    ".gross{font-size:32px;font-weight:700;min-height:42px;text-align:center}",
    ".tastenfeld{width:100%;max-width:560px}",
    ".tasten{display:flex;flex-wrap:wrap;margin:0 -3px}",
    ".taste{flex:1 1 17%;min-height:52px;margin:3px;border-radius:10px;border:1px solid var(--divider-color,#ccc);background:var(--secondary-background-color,#f3f3f3);font-size:20px;font-weight:600}",
    ".taste.fak{flex-basis:30%}",
    ".taste.gewaehlt{background:var(--primary-color);color:var(--text-primary-color,#fff)}",
    ".verlauf{margin-top:8px}",
    ".vzeile{display:flex;align-items:center;flex-wrap:wrap;font-size:14px;padding:2px 0;border-bottom:1px solid var(--divider-color,#eee)}",
    ".vzeile .wer{min-width:90px;font-weight:600}",
    ".vdart{min-height:40px;min-width:52px;margin:2px;border-radius:8px;border:1px solid var(--divider-color,#ccc);background:none;font-size:15px;position:relative}",
    ".bust{color:var(--error-color,#c62828);font-weight:600;margin-left:6px}",
    /* Turnier */
    ".partie{display:flex;align-items:center;min-height:52px;border-bottom:1px solid var(--divider-color,#ddd);padding:2px 0}",
    ".partie .nr{width:34px;color:var(--secondary-text-color);font-size:13px}",
    ".partie .wer{flex:1 1 auto;font-size:15px}",
    ".partie .erg{font-size:14px;color:var(--secondary-text-color);text-align:right;margin-left:6px}",
    ".partie.laeuft{background:rgba(127,127,127,.12)}",
    ".partie.naechste .wer{font-weight:700}",
    /* Ablaufdiagramm */
    ".ablauf{display:flex;align-items:stretch;overflow-x:auto;padding:4px 0 8px}",
    ".ab-spalte{flex:0 0 auto;min-width:160px;max-width:220px;display:flex;flex-direction:column}",
    ".ab-spalte h4{margin:4px 0;font-size:13px;color:var(--secondary-text-color);text-align:center}",
    ".ab-inhalt{flex:1 1 auto;display:flex;flex-direction:column;justify-content:space-around}",
    ".ab-pfeil{flex:0 0 auto;display:flex;align-items:center;font-size:24px;color:var(--secondary-text-color);padding:22px 4px 0}",
    ".ab-box{display:block;border:2px dashed var(--divider-color,#ccc);border-radius:10px;padding:6px 8px;margin:6px 0;background:none;text-align:left;font-size:14px;width:100%;box-sizing:border-box;color:inherit;font-family:inherit}",
    ".ab-box.fertig{border-style:solid;border-color:var(--success-color,#43a047)}",
    ".ab-box.aktiv{border-style:solid;border-color:var(--primary-color);background:rgba(3,169,244,.08)}",
    ".ab-box .s{font-weight:700}",
    ".ab-kopf{display:flex;justify-content:space-between;font-weight:700;margin-bottom:4px}",
    ".ab-zeile{display:flex;justify-content:space-between;padding:1px 0}",
    ".ab-zeile span+span{margin-left:10px;color:var(--secondary-text-color)}",
    ".ab-zeile.weiter{font-weight:700;color:var(--primary-color)}",
    ".ab-ziel{border-style:solid;border-color:#f9a825;text-align:center;font-size:18px;font-weight:700}",
    ".ab-legende{font-size:12px;color:var(--secondary-text-color)}",
    /* Siegerpodest */
    ".podest{display:flex;justify-content:center;align-items:flex-end;margin:12px 0 6px}",
    ".stufe{flex:0 1 150px;text-align:center;margin:0 4px}",
    ".pname{font-weight:700;font-size:18px;margin-bottom:6px;word-break:break-word}",
    ".p1 .pname{font-size:24px}",
    ".pblock{border-radius:10px 10px 0 0;display:flex;flex-direction:column;align-items:center;padding-top:8px;color:#fff;font-weight:700;text-shadow:0 1px 2px rgba(0,0,0,.35)}",
    ".p1 .pblock{height:140px;background:linear-gradient(#ffd54f,#f9a825)}",
    ".p2 .pblock{height:105px;background:linear-gradient(#e0e0e0,#9e9e9e)}",
    ".p3 .pblock{height:80px;background:linear-gradient(#ffcc80,#bf7a30)}",
    ".medaille{font-size:34px;line-height:1.1}",
    ".pzahl{font-size:26px}",
    /* Nächste Partie in der Zählansicht */
    ".danach{margin-left:auto;font-size:15px;color:var(--secondary-text-color);padding:0 6px}",
    ".naechstes{padding:12px;border-radius:12px;background:rgba(127,127,127,.1);margin-bottom:12px}",
    ".naechstes .wer{font-size:22px;font-weight:700;margin:4px 0}",
    /* Anzeige-Modus */
    ".anzeige .haelfte{background:none}",
    /* Namen wachsen mit der Bildschirmhöhe wie die Punkte, damit sie aus der Ferne lesbar sind */
    "@media (orientation:landscape){.haelfte .punkte{font-size:26vh}.anzeige .haelfte .punkte{font-size:38vh}.haelfte .name{font-size:7vh}.haelfte .spielername{font-size:5vh}.anzeige .haelfte .name{font-size:9vh}.anzeige .haelfte .spielername{font-size:6.5vh}}",
    "@media (orientation:landscape) and (max-height:500px){.haelfte{padding:2px 8px}.haelfte .punkte{font-size:18vh;margin:0}.haelfte .auf-marke{margin-top:2px;padding:2px 10px;font-size:15px}.haelfte .name{font-size:7vh}.haelfte .satzstand{font-size:14px}.haelfte .spielername{display:inline-block;margin:1px 3px;font-size:5.5vh}.saetze{min-height:48px;padding:0 8px}.leiste{padding:4px 8px}}",
    "@media (orientation:portrait){.haelfte .punkte{font-size:16vh}.anzeige .haelfte .punkte{font-size:22vh}.haelfte .name{font-size:4.5vh}.haelfte .spielername{font-size:3.5vh}.anzeige .haelfte .name{font-size:6vh}.anzeige .haelfte .spielername{font-size:4.5vh}}",
    "@media (max-width:500px){.haelfte .name{font-size:18px}.dspieler .rest{font-size:28px}.nav{padding:0 8px;font-size:14px}}",
  ].join("\n");

  class GameAssistantCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({ mode: "open" });
      this._s = null;
      this._ansicht = "auto";
      this._dialog = null;
      this._form = null;
      this._tform = null;
      this._toastText = "";
      this._warteschlange = [];
      this._verbunden = true;
      this._sendetGerade = false;
      this._dartEingabe = "scheibe";
      this._faktor = 1;
      this._korrektur = null;
      this._marker = {};
      this._korrigierenSchluessel = null;
      this._archiv = null;
      this._archivArt = "spiele";
      this._archivModul = null;
      this._turnierTab = "uebersicht";
      this._renderAusstehend = false;
      this._fehler = null;
    }

    setConfig(config) {
      if (!config || !config.station) {
        throw new Error("Bitte 'station' angeben (ID der Station aus Game Assistant).");
      }
      // spiele: Modul-ID oder Liste – nur diese Spiele anbieten (Standard: alle)
      // archiv: Archiv-Reiter zeigen (Standard: ja)
      // modus: bedienung | anzeige | statistik (nur Archiv, Bestenliste, Spieler)
      this._config = Object.assign({ modus: "bedienung", hoehe: "calc(100vh - 170px)", archiv: true }, config);
      var sp = this._config.spiele;
      this._spieleFilter = sp ? (Array.isArray(sp) ? sp : [sp]).map(String) : null;
      this._anzeige = this._config.modus === "anzeige";
      this._statistik = this._config.modus === "statistik";
      if (this._statistik) {
        this._ansicht = "archiv";
        this._archivArt = "beste";
      }
    }

    static getStubConfig() {
      return { station: "tischtennisplatte", modus: "bedienung" };
    }

    getCardSize() {
      return 12;
    }

    set hass(hass) {
      var erstes = !this._hass;
      this._hass = hass;
      if (erstes) {
        this._aufbauen();
        this._abonnieren();
      }
    }

    connectedCallback() {
      if (this._hass && !this._abo) this._abonnieren();
      // Statistik beim Wechsel auf den Tab frisch laden
      if (this._statistik && this._s) this._archivLaden();
    }

    disconnectedCallback() {
      this._abmelden();
    }

    // ------------------------------------------------------------------
    // Verbindung

    _abonnieren() {
      var self = this;
      var conn = this._hass && this._hass.connection;
      if (!conn || this._abo) return;
      this._abo = true;
      this._conn = conn;
      this._beiBereit = function () {
        self._verbunden = true;
        self._render();
        self._warteschlangeSenden();
      };
      this._beiGetrennt = function () {
        self._verbunden = false;
        self._render();
      };
      conn.addEventListener("ready", this._beiBereit);
      conn.addEventListener("disconnected", this._beiGetrennt);
      conn
        .subscribeMessage(
          function (stand) {
            self._fehler = null;
            self._standEmpfangen(stand);
          },
          { type: "game_assistant/abonnieren", station: this._config.station }
        )
        .then(function (unsub) {
          if (self._abo) self._unsub = unsub;
          else unsub();
        })
        .catch(function (err) {
          self._abo = false;
          self._fehler = "Station „" + self._config.station + "“ nicht gefunden: " + ((err && err.message) || err);
          self._stationenLaden();
          self._render();
        });
    }

    _abmelden() {
      if (this._unsub) {
        try {
          this._unsub();
        } catch (e) {
          /* Verbindung schon weg */
        }
      }
      this._unsub = null;
      this._abo = false;
      if (this._conn) {
        this._conn.removeEventListener("ready", this._beiBereit);
        this._conn.removeEventListener("disconnected", this._beiGetrennt);
      }
    }

    _stationenLaden() {
      var self = this;
      this._hass.connection.sendMessagePromise({ type: "game_assistant/stationen" }).then(function (r) {
        self._verfuegbar = r.stationen;
        self._render();
      }, function () {});
    }

    _standEmpfangen(stand) {
      var alt = this._s;
      this._s = stand;
      var spiel = stand.spiel;
      // Marker beim Aufnahmewechsel verwerfen
      if (spiel && spiel.stand && spiel.stand.art === "dart_x01") {
        var ids = {};
        (spiel.stand.aufnahme || []).forEach(function (d) { if (d.id) ids[d.id] = true; });
        for (var k in this._marker) if (!ids[k]) delete this._marker[k];
      }
      if (this._korrektur && (!spiel || !this._ereignisVorhanden(spiel, this._korrektur.id))) this._korrektur = null;
      if (alt && alt.spiel && !spiel) this._dialog = null;
      if (this._statistik) {
        var neu = stand.letztes_ergebnis && stand.letztes_ergebnis.id;
        if (!alt || neu !== (alt.letztes_ergebnis && alt.letztes_ergebnis.id)) this._archivLaden();
      }
      this._render();
    }

    _ereignisVorhanden(spiel, id) {
      var st = spiel.stand;
      if (!st || st.art !== "dart_x01") return false;
      var gefunden = false;
      var pruefen = function (darts) { darts.forEach(function (d) { if (d.id === id) gefunden = true; }); };
      pruefen(st.aufnahme || []);
      (st.aufnahmen || []).forEach(function (a) { pruefen(a.darts); });
      if (st.vorheriges_leg) st.vorheriges_leg.aufnahmen.forEach(function (a) { pruefen(a.darts); });
      return gefunden;
    }

    // Befehl senden. Punkte und Würfe gehen nie still verloren: ohne Verbindung
    // landen sie in der Warteschlange und werden mit derselben Aktions-ID nachgesendet.
    _befehl(befehl, daten, optionen) {
      optionen = optionen || {};
      var eintrag = { befehl: befehl, daten: daten || {}, aktion_id: neueId(), optionen: optionen };
      var wartbar = befehl === "ereignis" && WARTESCHLANGE_TYPEN[daten.typ];
      if (wartbar) {
        this._warteschlange.push(eintrag);
        this._render();
        this._warteschlangeSenden();
        return Promise.resolve(null);
      }
      if (!this._verbunden) {
        this._toast("Keine Verbindung – bitte warten");
        return Promise.resolve(null);
      }
      return this._senden(eintrag).then(
        (r) => this._antwort(eintrag, r),
        (err) => {
          this._toast("Fehler: " + ((err && err.message) || err));
          return null;
        }
      );
    }

    _senden(e) {
      return this._hass.connection.sendMessagePromise({ type: "game_assistant/befehl", befehl: e.befehl, daten: e.daten, aktion_id: e.aktion_id });
    }

    _warteschlangeSenden() {
      var self = this;
      if (this._sendetGerade || !this._warteschlange.length || !this._verbunden) return;
      this._sendetGerade = true;
      var e = this._warteschlange[0];
      this._senden(e).then(
        function (r) {
          self._warteschlange.shift();
          self._sendetGerade = false;
          self._antwort(e, r);
          self._render();
          self._warteschlangeSenden();
        },
        function () {
          // Verbindung weg: bleibt in der Warteschlange, nach "ready" erneut
          self._sendetGerade = false;
          self._render();
          if (self._hass.connection.connected) {
            setTimeout(function () { self._warteschlangeSenden(); }, 1000);
          }
        }
      );
    }

    _antwort(e, r) {
      if (!r) return null;
      if (!r.ok) {
        if (r.fehler === "bestaetigung_noetig" && e.optionen.nachfragen) {
          var self = this;
          var anzahl = (r.daten || []).length;
          this._dialog = {
            typ: "frage",
            titel: "Bestätigen",
            text: anzahl ? r.text + ": " + anzahl + " " + (anzahl === 1 ? "Eingabe wird" : "Eingaben werden") + " entfernt." : r.text + ".",
            ja: function () {
              var d = Object.assign({}, e.daten, { bestaetigt: true });
              if ("revision" in d && self._s && self._s.spiel && e.optionen.spielRevision) d.revision = self._s.spiel.revision;
              self._dialog = null;
              self._befehl(e.befehl, d, { danach: e.optionen.danach });
            },
          };
          this._render();
          return null;
        }
        this._toast(r.text || "Fehler");
        return null;
      }
      if (e.befehl === "ereignis" && e.daten.typ === "wurf" && e.optionen.marke && r.ereignis) {
        this._marker[r.ereignis] = e.optionen.marke;
      }
      if (e.optionen.danach) {
        e.optionen.danach(r);
        // HA schickt den neuen Stand oft schon vor der Antwort: danach neu zeichnen
        this._render();
      }
      return r;
    }

    _toast(text) {
      var self = this;
      this._toastText = text;
      this._render();
      clearTimeout(this._toastTimer);
      this._toastTimer = setTimeout(function () {
        self._toastText = "";
        self._render();
      }, 3500);
    }

    // ------------------------------------------------------------------
    // Aufbau und Ereignisse

    _aufbauen() {
      var self = this;
      var root = this.shadowRoot;
      root.innerHTML = "<style>" + STIL + '</style><div class="karte" id="karte"></div>';
      this._karte = root.getElementById("karte");
      root.addEventListener("click", function (ev) { self._klick(ev); });
      root.addEventListener("input", function (ev) { self._eingabe(ev); });
      root.addEventListener("change", function (ev) { self._eingabe(ev); });
      // Tastendrücke in Eingabefeldern nicht an HA-Kurzbefehle durchlassen
      ["keydown", "keyup", "keypress"].forEach(function (typ) {
        root.addEventListener(typ, function (ev) {
          var t = ev.composedPath ? ev.composedPath()[0] : ev.target;
          if (t && (t.tagName === "INPUT" || t.tagName === "SELECT" || t.tagName === "TEXTAREA")) ev.stopPropagation();
        });
      });
      root.addEventListener("focusout", function () {
        setTimeout(function () {
          if (self._renderAusstehend && !self._eingabeAktiv()) self._render();
        }, 0);
      });
      root.addEventListener("pointerdown", function (ev) { self._zeigerStart(ev); });
      root.addEventListener("pointermove", function (ev) { self._zeigerBewegung(ev); });
      root.addEventListener("pointerup", function (ev) { self._zeigerEnde(ev, false); });
      root.addEventListener("pointercancel", function (ev) { self._zeigerEnde(ev, true); });
      this._render();
    }

    _eingabeAktiv() {
      var a = this.shadowRoot.activeElement;
      return !!(a && (a.tagName === "INPUT" && a.type !== "checkbox" && a.type !== "button"));
    }

    _klick(ev) {
      if (this._anzeige) return;
      var el = ev.target.closest ? ev.target.closest("[data-a]") : null;
      if (!el) return;
      var a = el.getAttribute("data-a");
      var fn = this["_a_" + a];
      if (fn) fn.call(this, el.dataset, el, ev);
    }

    _eingabe(ev) {
      var el = ev.target;
      var feld = el.getAttribute && el.getAttribute("data-feld");
      if (!feld) return;
      var wert = el.type === "checkbox" ? el.checked : el.value;
      var teile = feld.split(".");
      var ziel = this;
      for (var i = 0; i < teile.length - 1; i++) ziel = ziel[teile[i]];
      ziel[teile[teile.length - 1]] = wert;
      if (ev.type === "change" && el.tagName === "SELECT") {
        if (feld.indexOf("_tform.") === 0) this._tformAngepasst(feld);
        this._render();
      }
    }

    // ------------------------------------------------------------------
    // Rendern

    _render() {
      if (!this._karte) return;
      if (this._eingabeAktiv()) {
        // Während der Eingabe eines Namens nicht neu aufbauen
        this._renderAusstehend = true;
        return;
      }
      this._renderAusstehend = false;
      var html = "";
      if (this._fehler) {
        html = '<div class="banner fehler">' + esc(this._fehler) + "</div>";
        if (this._verfuegbar) {
          html += '<div class="inhalt">Vorhandene Stationen: ' + this._verfuegbar.map(function (s) { return "<b>" + esc(s.id) + "</b> (" + esc(s.name) + ")"; }).join(", ") + "</div>";
        }
        this._karte.innerHTML = html;
        return;
      }
      if (!this._s) {
        this._karte.innerHTML = '<div class="inhalt hinweis">Verbinde …</div>';
        return;
      }
      this._karte.className = "karte" + (this._anzeige ? " anzeige" : "");
      if (!this._verbunden) {
        var n = this._warteschlange.length;
        html += '<div class="banner fehler">Keine Verbindung zu Home Assistant' + (n ? " – " + n + (n === 1 ? " Eingabe wartet und wird" : " Eingaben warten und werden") + " nachgesendet" : "") + "</div>";
      } else if (this._warteschlange.length > 2) {
        html += '<div class="banner info">Sende ' + this._warteschlange.length + " Eingaben …</div>";
      }
      var ansicht = this._aktuelleAnsicht();
      html += this._kopf(ansicht);
      html += this["_ansicht_" + ansicht]();
      if (this._dialog) html += '<div class="dialog-hg">' + this._dialogHtml() + "</div>";
      if (this._toastText) html += '<div class="toast">' + esc(this._toastText) + "</div>";
      this._karte.innerHTML = html;
    }

    _aktuelleAnsicht() {
      var s = this._s;
      if (this._statistik) return this._ansicht === "spieler" ? "spieler" : "archiv";
      if (this._anzeige) {
        if (s.spiel) return "live";
        if (s.turnier) return "turnier";
        return "start";
      }
      var a = this._ansicht;
      if (a === "auto") {
        if (s.spiel) return "live";
        if (s.turnier) return "turnier";
        return "start";
      }
      if (a === "live" && !s.spiel) return s.turnier ? "turnier" : "start";
      if (a === "turnier" && !s.turnier) return "start";
      return a;
    }

    _kopf(ansicht) {
      var s = this._s;
      var titel = esc(this._config.titel || s.station.name);
      if (s.spiel && s.spiel.kontext && s.spiel.kontext.partie_name) titel += " · " + esc(s.spiel.kontext.partie_name);
      if (this._anzeige) return '<div class="kopf"><span class="titel">' + titel + "</span></div>";
      if (this._statistik) {
        var k = '<div class="kopf"><span class="titel">' + esc(this._config.titel || "Statistik") + "</span>";
        k += '<button class="nav' + (ansicht === "archiv" ? " aktiv" : "") + '" data-a="ansicht" data-ziel="archiv">Ergebnisse</button>';
        k += '<button class="nav' + (ansicht === "spieler" ? " aktiv" : "") + '" data-a="ansicht" data-ziel="spieler">Spieler</button>';
        return k + "</div>";
      }
      var spielAktiv = ansicht === "live" || ansicht === "start" || ansicht === "spiel_neu" || ansicht === "turnier_neu";
      var h = '<div class="kopf"><span class="titel">' + titel + "</span>";
      h += '<button class="nav' + (spielAktiv ? " aktiv" : "") + '" data-a="ansicht" data-ziel="auto">' + (s.spiel ? "Spiel" : "Start") + "</button>";
      if (s.turnier) h += '<button class="nav' + (ansicht === "turnier" ? " aktiv" : "") + '" data-a="ansicht" data-ziel="turnier">Turnier</button>';
      if (this._config.archiv !== false) h += '<button class="nav' + (ansicht === "archiv" ? " aktiv" : "") + '" data-a="ansicht" data-ziel="archiv">Archiv</button>';
      h += '<button class="nav' + (ansicht === "spieler" ? " aktiv" : "") + '" data-a="ansicht" data-ziel="spieler">Spieler</button>';
      return h + "</div>";
    }

    _name(sid) {
      var sp = (this._s.spieler || []).filter(function (x) { return x.id === sid; })[0];
      return sp ? sp.name : "?";
    }

    // Module, die diese Karte anbietet (Option „spiele“)
    _module() {
      var f = this._spieleFilter;
      return (this._s.module || []).filter(function (m) { return !f || f.indexOf(m.id) >= 0; });
    }

    _modul(id) {
      return (this._s.module || []).filter(function (m) { return m.id === id; })[0];
    }

    // -- Start --------------------------------------------------------------

    _ansicht_start() {
      var s = this._s;
      var h = '<div class="inhalt">';
      if (s.letztes_ergebnis) {
        var e = s.letztes_ergebnis;
        h += '<div class="naechstes"><div class="klein-text">Letztes Ergebnis · ' + esc(e.modul_name) + (e.partie_name ? " · " + esc(e.partie_name) : "") + "</div>";
        h += '<div class="wer">' + this._ergebnisZeile(e) + "</div>";
        if (!this._anzeige) h += '<button class="knopf klein" data-a="ergebnis_ausblenden">Ausblenden</button>';
        h += "</div>";
      }
      if (this._anzeige) {
        if (!s.letztes_ergebnis) h += '<div class="hinweis">Kein laufendes Spiel.</div>';
        return h + "</div>";
      }
      if (s.turnier) {
        h += '<button class="knopf primaer" data-a="ansicht" data-ziel="turnier">Zum Turnier</button>';
      } else {
        h += '<div class="abschnitt"><h3>Freies Spiel</h3><div class="zeile">';
        this._module().forEach(function (m) {
          h += '<button class="knopf primaer" data-a="spiel_neu" data-modul="' + esc(m.id) + '">' + esc(m.name) + "</button>";
        });
        h += '</div></div><div class="abschnitt"><h3>Turnier</h3><div class="zeile">';
        this._module().forEach(function (m) {
          if (m.min_seiten <= 2 && m.max_seiten >= 2 && m.min_spieler_je_seite === 1) {
            h += '<button class="knopf" data-a="turnier_neu" data-modul="' + esc(m.id) + '">' + esc(m.name) + "-Turnier</button>";
          }
        });
        h += "</div></div>";
      }
      return h + "</div>";
    }

    _ergebnisZeile(e) {
      var erg = e.ergebnis;
      var namen = e.seiten.map(function (seite, i) {
        var n = esc(seite.name);
        return erg.platzierung[i] === 1 ? "<b>" + n + "</b>" : n;
      });
      return namen.join(" – ") + ' <span class="klein-text">' + esc(erg.text) + "</span>" + (e.handicap ? ' <span class="marke">Handicap</span>' : "");
    }

    // -- Neues Spiel ----------------------------------------------------------

    _a_spiel_neu(d) {
      var m = this._modul(d.modul);
      var optionen = {};
      m.optionen.forEach(function (o) { optionen[o.id] = o.standard; });
      var handicap = [];
      for (var i = 0; i < 8; i++) handicap.push({});
      this._form = { modul: m.id, doppel: false, anzahl: 2, slots: ["", "", "", "", "", "", "", ""], optionen: optionen, handicap: handicap };
      this._ansicht = "spiel_neu";
      this._render();
    }

    _spielerOptionen(gewaehlt, belegt) {
      var h = '<option value="">– Spieler –</option>';
      (this._s.spieler || []).forEach(function (sp) {
        if (belegt[sp.id] && sp.id !== gewaehlt) return;
        h += '<option value="' + esc(sp.id) + '"' + (sp.id === gewaehlt ? " selected" : "") + ">" + esc(sp.name) + "</option>";
      });
      return h;
    }

    _ansicht_spiel_neu() {
      var f = this._form;
      if (!f) return this._ansicht_start();
      var m = this._modul(f.modul);
      var self = this;
      var belegt = {};
      f.slots.forEach(function (x) { if (x) belegt[x] = true; });
      var h = '<div class="inhalt"><h2 style="margin:4px 0 8px">' + esc(m.name) + "</h2>";
      var slot = function (i) {
        return '<select data-feld="_form.slots.' + i + '">' + self._spielerOptionen(f.slots[i], belegt) + "</select>";
      };
      if (f.modul === "tischtennis") {
        h += '<div class="zeile"><button class="knopf' + (!f.doppel ? " gewaehlt" : "") + '" data-a="form_doppel" data-wert="0">Einzel</button>';
        h += '<button class="knopf' + (f.doppel ? " gewaehlt" : "") + '" data-a="form_doppel" data-wert="1">Doppel</button></div>';
        h += '<div class="abschnitt"><h3>Seite 1</h3><div class="zeile">' + slot(0) + (f.doppel ? slot(1) : "") + "</div>";
        h += '<h3>Seite 2</h3><div class="zeile">' + slot(2) + (f.doppel ? slot(3) : "") + "</div></div>";
        h += this._handicapTT(f);
        h += this._optionenTT(f.optionen, "_form.optionen", f.doppel, true);
      } else {
        h += '<div class="abschnitt"><h3>Spieler</h3><div class="zeile">';
        for (var n = m.min_seiten; n <= m.max_seiten; n++) {
          h += '<button class="knopf klein' + (f.anzahl === n ? " gewaehlt" : "") + '" data-a="form_anzahl" data-wert="' + n + '">' + n + "</button>";
        }
        h += '</div><div class="zeile">';
        for (var i = 0; i < f.anzahl; i++) h += slot(i);
        h += "</div></div>";
        h += this._optionenDart(f.optionen, "_form.optionen");
        if (f.optionen.double_out) h += this._handicapDart(f);
      }
      h += '<div class="zeile"><button class="knopf" data-a="spieler_schnell">+ Neuer Spieler</button></div>';
      h += '<div class="zeile"><button class="knopf" data-a="ansicht" data-ziel="start">Abbrechen</button><button class="knopf primaer" data-a="spiel_starten">Spiel starten</button></div>';
      return h + "</div>";
    }

    // Handicap: Punktvorgabe je Seite (Tischtennis)
    _handicapTT(f) {
      var self = this;
      var nm = function (seite) {
        var idx = f.doppel ? [seite * 2, seite * 2 + 1] : [seite * 2];
        var namen = idx.filter(function (i) { return f.slots[i]; }).map(function (i) { return self._name(f.slots[i]); });
        return namen.length ? namen.join(" / ") : "Seite " + (seite + 1);
      };
      var h = '<div class="abschnitt"><h3>Handicap: Punktvorgabe je Satz</h3>';
      [0, 1].forEach(function (seite) {
        h += '<div class="klein-text">' + esc(nm(seite)) + '</div><div class="zeile">' + self._auswahlKnoepfe("_form.handicap." + seite + ".vorgabe", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], f.handicap[seite].vorgabe || 0) + "</div>";
      });
      return h + '<div class="hinweis">Die Seite beginnt jeden Satz mit so vielen Punkten. Satzgewinn weiter mit 11 und 2 Punkten Abstand.</div></div>';
    }

    // Handicap: einzelne Spieler ohne Double Out (Dart)
    _handicapDart(f) {
      var h = '<div class="abschnitt"><h3>Handicap: ohne Double Out</h3><div class="zeile">';
      for (var i = 0; i < f.anzahl; i++) {
        var an = !!f.handicap[i].ohne_double_out;
        var name = f.slots[i] ? this._name(f.slots[i]) : "Spieler " + (i + 1);
        h += '<button class="knopf klein' + (an ? " gewaehlt" : "") + '" data-a="setzen" data-feld-ziel="_form.handicap.' + i + '.ohne_double_out" data-wert="' + (an ? "false" : "true") + '">' + esc(name) + "</button>";
      }
      return h + '</div><div class="hinweis">Markierte Spieler dürfen mit jedem Feld auf 0 kommen.</div></div>';
    }

    _auswahlKnoepfe(feld, werte, aktuell, beschriftung) {
      var h = "";
      werte.forEach(function (w, i) {
        h += '<button class="knopf klein' + (String(aktuell) === String(w) ? " gewaehlt" : "") + '" data-a="setzen" data-feld-ziel="' + feld + '" data-wert="' + esc(JSON.stringify(w)) + '">' + esc(beschriftung ? beschriftung[i] : w) + "</button>";
      });
      return h;
    }

    _optionenTT(o, pfad, doppel, mitStart) {
      var h = '<div class="abschnitt"><h3>Gewinnsätze</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".gewinnsaetze", [1, 2, 3, 4], o.gewinnsaetze) + "</div>";
      h += '<h3>Seitenwechsel</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".seitenwechsel", [true, false], o.seitenwechsel, ["An", "Aus"]) + "</div>";
      if (mitStart) {
        h += '<h3>Erster Aufschlag</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".erster_aufschlag", [0, 1], o.erster_aufschlag, ["Seite 1", "Seite 2"]) + "</div>";
        if (doppel) {
          var f = this._form;
          var aufSeite = o.erster_aufschlag;
          var nm = function (i) { return f.slots[i] ? this._name(f.slots[i]) : "Spieler " + ((i % 2) + 1); }.bind(this);
          var a = aufSeite === 0 ? [0, 1] : [2, 3], r = aufSeite === 0 ? [2, 3] : [0, 1];
          h += '<h3>Erster Aufschläger</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".erster_aufschlaeger", [0, 1], o.erster_aufschlaeger, [nm(a[0]), nm(a[1])]) + "</div>";
          h += '<h3>Erster Rückschläger</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".erster_rueckschlaeger", [0, 1], o.erster_rueckschlaeger, [nm(r[0]), nm(r[1])]) + "</div>";
        }
      }
      return h + "</div>";
    }

    _optionenDart(o, pfad) {
      var h = '<div class="abschnitt"><h3>Startwert</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".startwert", [301, 501], o.startwert) + "</div>";
      h += '<h3>Double Out</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".double_out", [true, false], o.double_out, ["An", "Aus"]) + "</div>";
      h += '<h3>Gewinn-Legs</h3><div class="zeile">' + this._auswahlKnoepfe(pfad + ".gewinn_legs", [1, 2, 3, 4, 5], o.gewinn_legs) + "</div>";
      return h + "</div>";
    }

    _a_setzen(d, el) {
      var teile = el.getAttribute("data-feld-ziel").split(".");
      var ziel = this;
      for (var i = 0; i < teile.length - 1; i++) ziel = ziel[teile[i]];
      ziel[teile[teile.length - 1]] = JSON.parse(d.wert);
      if (teile[0] === "_tform") this._tformAngepasst(teile.join("."));
      this._render();
    }

    _a_form_doppel(d) {
      this._form.doppel = d.wert === "1";
      this._render();
    }

    _a_form_anzahl(d) {
      this._form.anzahl = parseInt(d.wert, 10);
      this._render();
    }

    _a_spiel_starten() {
      var f = this._form;
      if (!f) return; // Formular schon abgeschickt
      var seiten = [];
      if (f.modul === "tischtennis") {
        seiten = f.doppel ? [[f.slots[0], f.slots[1]], [f.slots[2], f.slots[3]]] : [[f.slots[0]], [f.slots[2]]];
      } else {
        for (var i = 0; i < f.anzahl; i++) seiten.push([f.slots[i]]);
      }
      var fehlt = seiten.some(function (s) { return s.some(function (x) { return !x; }); });
      if (fehlt) {
        this._toast("Bitte alle Spieler auswählen");
        return;
      }
      var self = this;
      this._befehl(
        "spiel_starten",
        {
          station: this._s.station.id,
          modul: f.modul,
          seiten: seiten.map(function (s, i) { return { spieler: s, handicap: f.handicap[i] }; }),
          optionen: f.optionen,
        },
        { danach: function () { self._ansicht = "auto"; self._form = null; } }
      );
    }

    _a_ansicht(d) {
      this._ansicht = d.ziel;
      this._dialog = null;
      if (d.ziel === "archiv") this._archivLaden();
      this._render();
    }

    _a_ergebnis_ausblenden() {
      this._befehl("letztes_ergebnis_ausblenden", { station: this._s.station.id });
    }

    // -- Live -----------------------------------------------------------------

    _ansicht_live() {
      var spiel = this._s.spiel;
      if (!spiel) return this._ansicht_start();
      var art = spiel.stand.art;
      if (art === "tischtennis") return this._liveTT(spiel);
      if (art === "dart_x01") return this._liveDart(spiel);
      return '<div class="inhalt">' + esc(spiel.modul_name) + ": keine Ansicht vorhanden.</div>";
    }

    _entschiedenLeiste(spiel) {
      if (!spiel.entschieden || this._anzeige) return "";
      var e = spiel.ergebnis;
      var sieger = spiel.einstellungen.seiten.filter(function (s, i) { return e.platzierung[i] === 1; }).map(function (s) { return s.name; });
      return (
        '<div class="entschieden"><span class="text">' + esc(sieger.join(", ")) + " gewinnt · " + esc(e.text) + "</span>" +
        '<button class="knopf" data-a="korrigieren">Korrigieren</button>' +
        '<button class="knopf primaer" data-a="abschliessen">Ergebnis übernehmen</button></div>'
      );
    }

    _wartendFuer(seite) {
      var n = 0;
      this._warteschlange.forEach(function (e) {
        if (e.daten.typ === "punkt" && e.daten.daten.seite === seite) n++;
      });
      return n;
    }

    _liveTT(spiel) {
      var st = spiel.stand;
      var seiten = spiel.einstellungen.seiten;
      var self = this;
      var h = '<div class="tt" style="height:' + esc(this._config.hoehe) + ';min-height:260px">';
      // Bisherige Sätze, antippbar zum Bearbeiten
      h += '<div class="saetze">';
      st.saetze.forEach(function (s, i) {
        h += '<button class="satzchip" data-a="satz_bearbeiten" data-satz="' + i + '">S' + (i + 1) + " " + s[0] + ":" + s[1] + "</button>";
      });
      if (!st.beendet) {
        h += '<button class="satzchip laufend" data-a="satz_bearbeiten" data-satz="' + st.saetze.length + '">Satz ' + st.satz_nr + (st.entscheidungssatz ? " · Entscheidung" : "") + "</button>";
      }
      h += this._danachHtml(spiel) + "</div>";
      h += this._entschiedenLeiste(spiel);
      var reihenfolge = [st.links, 1 - st.links];
      h += '<div class="haelften">';
      reihenfolge.forEach(function (seite) {
        var auf = !st.beendet && st.aufschlag.seite === seite;
        var sieger = st.beendet && st.sieger === seite;
        h += '<div class="haelfte' + (sieger ? " sieger" : "") + '" ' + (st.beendet ? "" : 'data-a="punkt" data-seite="' + seite + '"') + ">";
        var w = self._wartendFuer(seite);
        if (w) h += '<span class="wartend">+' + w + "</span>";
        if (st.doppel) {
          h += "<div>";
          seiten[seite].spieler.forEach(function (sp, i) {
            var cls = "";
            if (!st.beendet && st.aufschlag.seite === seite && st.aufschlag.spieler === i) cls = " auf";
            if (!st.beendet && st.rueckschlag.seite === seite && st.rueckschlag.spieler === i) cls = " rueck";
            h += '<span class="spielername' + cls + '">' + esc(sp.name) + "</span>";
          });
          h += "</div>";
        } else {
          h += '<div class="name">' + esc(seiten[seite].name) + "</div>";
        }
        h += '<div class="punkte">' + (st.beendet ? st.satzgewinne[seite] : st.punkte[seite]) + "</div>";
        var vg = st.vorgabe && st.vorgabe[seite] ? " · Vorgabe " + st.vorgabe[seite] : "";
        h += '<div class="satzstand">' + (st.beendet ? "Sätze" : "Sätze " + st.satzgewinne[seite] + vg) + "</div>";
        h += '<div class="auf-marke' + (auf ? "" : " leer") + '">● Aufschlag' + (auf ? " (" + st.aufschlaege_uebrig + ")" : "") + "</div>";
        h += "</div>";
      });
      h += "</div>";
      if (!this._anzeige) {
        // Rückgängig links unten, abgesetzt von den Tippflächen
        h += '<div class="leiste">';
        h += '<button class="knopf' + this._rueckgaengigKlasse(spiel) + '" data-a="rueckgaengig">↶ Rückgängig</button>';
        h += '<span class="platz"></span>';
        if (spiel.kann_wiederholen) h += '<button class="knopf" data-a="wiederholen">↷ Wiederholen</button>';
        if (!st.beendet) h += '<button class="knopf" data-a="seiten_tauschen">⇄ Seiten tauschen</button>';
        if (st.aufschlag_waehlbar && (st.doppel || st.saetze.length === 0)) h += '<button class="knopf" data-a="aufschlag_dialog">Aufschlag wählen</button>';
        h += '<button class="knopf" data-a="menue">☰</button>';
        h += "</div>";
      }
      return h + "</div>";
    }

    _rev() {
      return this._s.spiel ? this._s.spiel.revision : null;
    }

    _a_punkt(d, el) {
      el.classList.add("druck");
      setTimeout(function () { el.classList.remove("druck"); }, 150);
      this._befehl("ereignis", { station: this._s.station.id, typ: "punkt", daten: { seite: parseInt(d.seite, 10) } });
    }

    // Nach Spielende erst nach „Korrigieren“: ein versehentliches Rückgängig
    // soll ein entschiedenes Spiel nicht wieder öffnen.
    _korrekturFreigegeben(spiel) {
      return !spiel.entschieden || this._korrigierenSchluessel === spiel.id + ":" + spiel.revision;
    }

    // " aus": nichts rückgängig zu machen; " gesperrt": antippbar, erklärt „Korrigieren“
    _rueckgaengigKlasse(spiel) {
      if (!spiel.kann_rueckgaengig) return " aus";
      return this._korrekturFreigegeben(spiel) ? "" : " gesperrt";
    }

    _a_rueckgaengig() {
      var spiel = this._s && this._s.spiel;
      if (spiel && !this._korrekturFreigegeben(spiel)) {
        this._toast("Spiel ist entschieden – zum Ändern erst „Korrigieren“ tippen");
        return;
      }
      if (this._warteschlange.length) {
        this._toast("Eingaben werden noch gesendet");
        return;
      }
      this._befehl("rueckgaengig", { station: this._s.station.id, revision: this._rev() });
    }

    _a_wiederholen() {
      this._befehl("wiederholen", { station: this._s.station.id, revision: this._rev() });
    }

    _a_seiten_tauschen() {
      this._befehl("ereignis", { station: this._s.station.id, typ: "seiten_tauschen", daten: {} });
    }

    _a_korrigieren() {
      this._korrigierenSchluessel = this._s.spiel.id + ":" + this._s.spiel.revision;
      this._toast("Korrektur frei: Rückgängig oder Satz bzw. Wurf antippen");
    }

    _a_abschliessen() {
      var self = this;
      this._befehl("abschliessen", { station: this._s.station.id, revision: this._rev() }, { danach: function () { self._ansicht = "auto"; } });
    }

    _a_satz_bearbeiten(d) {
      this._dialog = { typ: "satz", satz: parseInt(d.satz, 10) };
      this._render();
    }

    _a_punkt_umdrehen(d) {
      this._befehl(
        "bearbeiten",
        { station: this._s.station.id, revision: this._rev(), ereignis: d.id, daten: { seite: 1 - parseInt(d.seite, 10) } },
        { nachfragen: true, spielRevision: true }
      );
    }

    _a_punkt_loeschen(d) {
      this._befehl("bearbeiten", { station: this._s.station.id, revision: this._rev(), ereignis: d.id, loeschen: true }, { nachfragen: true, spielRevision: true });
    }

    _a_menue() {
      this._dialog = { typ: "menue" };
      this._render();
    }

    _a_dialog_zu() {
      this._dialog = null;
      this._render();
    }

    _a_aufschlag_dialog() {
      var st = this._s.spiel.stand;
      this._dialog = { typ: "aufschlag", seite: st.aufschlag.seite, auf: st.aufschlag.spieler, rueck: st.rueckschlag.spieler };
      this._render();
    }

    _a_aufschlag_setzen() {
      var dl = this._dialog;
      var st = this._s.spiel.stand;
      var daten = st.saetze.length === 0 ? { seite: dl.seite, aufschlaeger: dl.auf, rueckschlaeger: dl.rueck } : { aufschlaeger: dl.auf };
      this._dialog = null;
      this._befehl("ereignis", { station: this._s.station.id, typ: "aufschlag_waehlen", daten: daten });
    }

    _a_dialog_wert(d) {
      this._dialog[d.feld] = JSON.parse(d.wert);
      this._render();
    }

    _a_ergebnis_dialog() {
      var spiel = this._s.spiel;
      this._dialog = this._ergebnisDialogNeu(spiel.modul, spiel.einstellungen.seiten.map(function (s) { return s.name; }), spiel.einstellungen.optionen, null);
      this._render();
    }

    _ergebnisDialogNeu(modul, namen, optionen, partie) {
      if (modul === "tischtennis") {
        var anzahl = optionen.gewinnsaetze * 2 - 1;
        var saetze = [];
        for (var i = 0; i < anzahl; i++) saetze.push(["", ""]);
        return { typ: "ergebnis", modul: modul, namen: namen, saetze: saetze, partie: partie };
      }
      return { typ: "ergebnis", modul: modul, namen: namen, legs: namen.map(function () { return ""; }), partie: partie, gewinn_legs: optionen.gewinn_legs };
    }

    _a_ergebnis_senden() {
      var dl = this._dialog;
      var daten;
      if (dl.modul === "tischtennis") {
        var saetze = dl.saetze.filter(function (s) { return s[0] !== "" && s[1] !== ""; }).map(function (s) { return [parseInt(s[0], 10), parseInt(s[1], 10)]; });
        daten = { saetze: saetze };
      } else {
        daten = { legs: dl.legs.map(function (x) { return parseInt(x || "0", 10); }) };
      }
      this._ergebnisAbschicken("ergebnis", daten);
    }

    _a_kampflos(d) {
      this._ergebnisAbschicken("kampflos", { sieger: parseInt(d.sieger, 10) });
    }

    _ergebnisAbschicken(typ, daten) {
      var dl = this._dialog;
      var self = this;
      var danach = function () { self._dialog = null; };
      if (dl.partie) {
        var t = this._s.turnier;
        this._befehl("turnier_ergebnis", { turnier: t.id, partie: dl.partie, revision: t.revision, typ: typ, daten: daten }, { danach: danach });
      } else {
        this._befehl("ereignis", { station: this._s.station.id, typ: typ, daten: daten, revision: this._rev() }, { danach: danach });
      }
    }

    _a_kampflos_dialog() {
      var spiel = this._s.spiel;
      this._dialog = { typ: "kampflos", namen: spiel.einstellungen.seiten.map(function (s) { return s.name; }), partie: null };
      this._render();
    }

    _a_spiel_abbrechen() {
      var self = this;
      this._dialog = {
        typ: "frage",
        titel: "Spiel abbrechen?",
        text: "Das laufende Spiel wird verworfen und nicht archiviert.",
        ja: function () {
          self._dialog = null;
          self._befehl("spiel_abbrechen", { station: self._s.station.id, revision: self._rev() });
        },
      };
      this._render();
    }

    _a_frage_ja() {
      var fn = this._dialog && this._dialog.ja;
      if (fn) fn();
    }

    // -- Dart -------------------------------------------------------------------

    _liveDart(spiel) {
      var st = spiel.stand;
      var seiten = spiel.einstellungen.seiten;
      var self = this;
      var h = '<div class="dart">' + this._entschiedenLeiste(spiel).replace('class="entschieden"', 'class="entschieden" style="flex:1 1 100%"');
      h += '<div class="links">';
      h += '<div class="klein-text">' + st.startwert + (st.double_out ? " · Double Out" : "") + " · Leg " + st.leg_nr + " · " + st.gewinn_legs + " Gewinn-Legs</div>";
      var danach = this._danachHtml(spiel);
      if (danach) h += '<div style="margin:2px 0">' + danach.replace('class="danach"', 'class="danach" style="margin-left:0;padding:0"') + "</div>";
      seiten.forEach(function (s, i) {
        var amZug = st.am_zug === i;
        h += '<div class="dspieler' + (amZug ? " am-zug" : "") + '"><span class="name">' + (st.beginner === i ? "◉ " : "") + esc(s.name) + (st.double_out && st.ohne_double_out && st.ohne_double_out[i] ? ' <span class="marke">ohne DO</span>' : "") + "</span>";
        h += '<span class="rest">' + (st.beendet && st.sieger === i ? "🏆" : st.rest[i]) + "</span>";
        h += '<span class="werte">Legs ' + st.legs[i] + "<br>Ø " + st.average[i].toFixed(1) + (st.hoechstes_finish[i] ? "<br>Finish " + st.hoechstes_finish[i] : "") + "</span></div>";
      });
      if (!st.beendet) {
        h += '<div class="aufnahme">';
        for (var i = 0; i < 3; i++) {
          var dd = st.aufnahme[i];
          if (dd) {
            var korr = this._korrektur && this._korrektur.id === dd.id;
            h += '<button class="dslot voll' + (korr ? " korr" : "") + '" ' + (dd.id && !this._anzeige ? 'data-a="dart_waehlen" data-id="' + dd.id + '" data-text="' + esc(dd.text) + '"' : "") + ">" + esc(dd.text) + this._quelleMarke(dd) + "</button>";
          } else {
            h += '<button class="dslot">' + (i + 1) + "</button>";
          }
        }
        h += '<span class="asumme">' + st.aufnahme_summe + "</span></div>";
      }
      h += this._dartVerlauf(st, seiten);
      h += "</div>";
      if (!this._anzeige && !st.beendet) {
        h += '<div class="rechts">';
        if (this._korrektur) {
          h += '<div class="banner info" style="width:100%;box-sizing:border-box">Dart „' + esc(this._korrektur.text) + '“ korrigieren: neues Feld setzen <button class="knopf klein" data-a="korrektur_ende">Abbrechen</button></div>';
        }
        h += '<div class="gross" id="gross">' + (st.am_zug !== null ? esc(seiten[st.am_zug].name) + " · Rest " + st.rest[st.am_zug] : "") + "</div>";
        h += this._dartEingabe === "scheibe" ? this._scheibeHtml(st) : this._tastenfeldHtml();
        h += '<div class="zeile" style="justify-content:center">';
        h += '<button class="knopf' + this._rueckgaengigKlasse(spiel) + '" data-a="rueckgaengig">↶</button>';
        h += '<button class="knopf" data-a="taste" data-feld="0">Daneben</button>';
        h += '<button class="knopf' + (st.aufnahme.length ? "" : " aus") + '" data-a="aufnahme_beenden">Aufnahme beenden</button>';
        h += '<button class="knopf" data-a="dart_eingabe">' + (this._dartEingabe === "scheibe" ? "Tastenfeld" : "Scheibe") + "</button>";
        if (spiel.kann_wiederholen) h += '<button class="knopf" data-a="wiederholen">↷</button>';
        h += '<button class="knopf" data-a="menue">☰</button></div>';
        h += "</div>";
      } else if (!this._anzeige) {
        h += '<div class="rechts"><div class="zeile"><button class="knopf' + this._rueckgaengigKlasse(spiel) + '" data-a="rueckgaengig">↶ Rückgängig</button><button class="knopf" data-a="menue">☰</button></div></div>';
      }
      return h + "</div>";
    }

    _quelleMarke(d) {
      var q = { kamera: "K", aktion: "A", auto: "–" }[d.quelle];
      if (!q) return "";
      return '<span class="quelle">' + q + (d.sicherheit !== undefined ? " " + Math.round(d.sicherheit * 100) + "%" : "") + "</span>";
    }

    _dartVerlauf(st, seiten) {
      var self = this;
      var zeilen = (st.aufnahmen || []).slice(-8).reverse();
      if (!zeilen.length && st.vorheriges_leg) zeilen = st.vorheriges_leg.aufnahmen.slice(-4).reverse();
      if (!zeilen.length) return "";
      var h = '<div class="verlauf"><div class="klein-text">Bisherige Aufnahmen (antippen zum Korrigieren)</div>';
      zeilen.forEach(function (a) {
        h += '<div class="vzeile"><span class="wer">' + esc(seiten[a.seite].name) + "</span>";
        a.darts.forEach(function (d) {
          var korr = self._korrektur && self._korrektur.id === d.id;
          h += '<button class="vdart' + (korr ? " dslot korr" : "") + '" ' + (d.id && !self._anzeige ? 'data-a="dart_waehlen" data-id="' + d.id + '" data-text="' + esc(d.text) + '"' : "") + ">" + esc(d.text) + self._quelleMarke(d) + "</button>";
        });
        h += " = " + a.summe + (a.bust ? '<span class="bust">überworfen</span>' : "") + (a.checkout ? '<span class="bust" style="color:var(--success-color,#2e7d32)">Finish</span>' : "") + " · Rest " + a.rest + "</div>";
      });
      return h + "</div>";
    }

    _scheibeHtml(st) {
      var marken = "";
      var self = this;
      st.aufnahme.forEach(function (d, i) {
        var p = d.id && self._marker[d.id];
        if (!p) p = feldMitte(d.feld, d.faktor, i + 1);
        marken += '<g class="sb-marke"><circle cx="' + p[0].toFixed(1) + '" cy="' + p[1].toFixed(1) + '" r="4.5"/><text x="' + p[0].toFixed(1) + '" y="' + p[1].toFixed(1) + '">' + (i + 1) + "</text></g>";
      });
      return (
        '<div class="brett" id="brett"><svg viewBox="-106 -106 212 212" data-brett="1">' + SCHEIBE + '<path id="hl" class="sb-hl" d=""/>' + marken + '</svg><div class="finger" id="finger" style="display:none"></div></div>'
      );
    }

    _tastenfeldHtml() {
      var h = '<div class="tastenfeld"><div class="tasten">';
      var self = this;
      [[1, "Single"], [2, "Double"], [3, "Triple"]].forEach(function (f) {
        h += '<button class="taste fak' + (self._faktor === f[0] ? " gewaehlt" : "") + '" data-a="faktor" data-wert="' + f[0] + '">' + f[1] + "</button>";
      });
      h += '</div><div class="tasten">';
      for (var i = 1; i <= 20; i++) h += '<button class="taste" data-a="taste" data-feld="' + i + '">' + i + "</button>";
      h += '<button class="taste" data-a="taste" data-feld="25">25</button><button class="taste" data-a="taste" data-feld="50">Bull</button>';
      return h + "</div></div>";
    }

    _a_dart_eingabe() {
      this._dartEingabe = this._dartEingabe === "scheibe" ? "tastenfeld" : "scheibe";
      this._render();
    }

    _a_faktor(d) {
      this._faktor = parseInt(d.wert, 10);
      this._render();
    }

    _a_taste(d) {
      var feld = parseInt(d.feld, 10);
      var faktor = this._faktor;
      if (feld === 0) faktor = 0;
      if (feld === 50) {
        feld = 25;
        faktor = 2;
      }
      if (feld === 25 && faktor === 3) faktor = 1;
      this._faktor = 1; // springt nach jedem Dart auf Single zurück
      this._wurf(feld, faktor, "tastenfeld", null);
    }

    _a_aufnahme_beenden() {
      this._befehl("ereignis", { station: this._s.station.id, typ: "aufnahme_beenden", daten: {} });
    }

    _a_dart_waehlen(d) {
      if (this._korrektur && this._korrektur.id === d.id) this._korrektur = null;
      else this._korrektur = { id: d.id, text: d.text };
      this._render();
    }

    _a_korrektur_ende() {
      this._korrektur = null;
      this._render();
    }

    _wurf(feld, faktor, quelle, marke) {
      var station = this._s.station.id;
      if (this._korrektur) {
        var id = this._korrektur.id;
        this._korrektur = null;
        if (marke) this._marker[id] = marke;
        this._befehl(
          "bearbeiten",
          { station: station, revision: this._rev(), ereignis: id, daten: { feld: feld, faktor: faktor, quelle: quelle, position: null, sicherheit: null } },
          { nachfragen: true, spielRevision: true }
        );
        this._render();
        return;
      }
      this._befehl("ereignis", { station: station, typ: "wurf", daten: { feld: feld, faktor: faktor, quelle: quelle } }, { marke: marke });
    }

    // Dartscheibe: Berühren hebt hervor, Verschieben korrigiert, Loslassen übernimmt
    _brettPunkt(ev) {
      var svg = this.shadowRoot.querySelector("svg[data-brett]");
      if (!svg) return null;
      var r = svg.getBoundingClientRect();
      var x = ((ev.clientX - r.left) / r.width) * 212 - 106;
      var y = ((ev.clientY - r.top) / r.height) * 212 - 106;
      return { x: x, y: y, svg: svg, rect: r };
    }

    _zeigerStart(ev) {
      if (this._anzeige) return;
      var t = ev.target;
      var svg = t && t.closest ? t.closest("svg[data-brett]") : null;
      if (!svg) return;
      ev.preventDefault();
      try {
        svg.setPointerCapture(ev.pointerId);
      } catch (e) {
        /* ältere WebViews */
      }
      this._zeiger = ev.pointerId;
      this._zeigerBewegung(ev);
    }

    _zeigerBewegung(ev) {
      if (this._zeiger === undefined || this._zeiger !== ev.pointerId) return;
      var p = this._brettPunkt(ev);
      if (!p) return;
      var t = treffer(p.x, p.y);
      this._aktuellerTreffer = { t: t, x: p.x, y: p.y };
      var hl = this.shadowRoot.getElementById("hl");
      if (hl) hl.setAttribute("d", trefferPfad(t));
      var text = t.ring === "daneben" ? "Daneben" : dartText(t.feld, t.faktor);
      var gross = this.shadowRoot.getElementById("gross");
      if (gross) gross.textContent = text;
      var finger = this.shadowRoot.getElementById("finger");
      var brett = this.shadowRoot.getElementById("brett");
      if (finger && brett) {
        var br = brett.getBoundingClientRect();
        finger.style.display = "block";
        finger.style.left = ev.clientX - br.left + "px";
        finger.style.top = Math.max(ev.clientY - br.top - 40, 30) + "px";
        finger.textContent = text;
      }
    }

    _zeigerEnde(ev, abbruch) {
      if (this._zeiger === undefined || this._zeiger !== ev.pointerId) return;
      this._zeiger = undefined;
      var aktuell = this._aktuellerTreffer;
      this._aktuellerTreffer = null;
      var finger = this.shadowRoot.getElementById("finger");
      if (finger) finger.style.display = "none";
      if (abbruch || !aktuell) {
        this._render();
        return;
      }
      var t = aktuell.t;
      // Tipps auf die Scheibe ohne Position speichern (Ringe sind verbreitert)
      this._wurf(t.feld, t.faktor, "scheibe", t.ring === "daneben" ? null : [aktuell.x, aktuell.y]);
    }

    // -- Dialoge ----------------------------------------------------------------

    _dialogHtml() {
      var dl = this._dialog;
      var self = this;
      var h = '<div class="dialog">';
      var zu = '<button class="knopf" data-a="dialog_zu">Schließen</button>';
      if (dl.typ === "frage") {
        h += "<h2>" + esc(dl.titel) + "</h2><p>" + esc(dl.text) + '</p><div class="zeile"><button class="knopf" data-a="dialog_zu">Abbrechen</button><button class="knopf primaer" data-a="frage_ja">Ja</button></div>';
      } else if (dl.typ === "menue") {
        var spiel = this._s.spiel;
        h += "<h2>Spiel</h2><div class=\"zeile\" style=\"flex-direction:column;align-items:stretch\">";
        if (spiel && !spiel.entschieden) {
          h += '<button class="knopf" data-a="ergebnis_dialog">Ergebnis direkt eintragen</button>';
          h += '<button class="knopf" data-a="kampflos_dialog">Kampflos</button>';
        }
        if (spiel) h += '<button class="knopf gefahr" data-a="spiel_abbrechen">Spiel abbrechen</button>';
        h += "</div>" + zu;
      } else if (dl.typ === "satz") {
        h += '<div class="zeile" style="justify-content:flex-end;margin:-8px -4px 0">' + zu + "</div>" + this._satzDialog(dl.satz);
      } else if (dl.typ === "aufschlag") {
        var st = this._s.spiel.stand;
        var seiten = this._s.spiel.einstellungen.seiten;
        h += "<h2>Aufschlag wählen</h2>";
        if (st.saetze.length === 0) {
          h += '<div class="klein-text">Aufschlagende Seite</div><div class="zeile">';
          [0, 1].forEach(function (i) {
            h += '<button class="knopf' + (dl.seite === i ? " gewaehlt" : "") + '" data-a="dialog_wert" data-feld="seite" data-wert="' + i + '">' + esc(seiten[i].name) + "</button>";
          });
          h += "</div>";
        }
        var aufSeite = st.saetze.length === 0 ? dl.seite : st.aufschlag.seite;
        if (st.doppel) {
          h += '<div class="klein-text">Aufschläger</div><div class="zeile">';
          seiten[aufSeite].spieler.forEach(function (sp, i) {
            h += '<button class="knopf' + (dl.auf === i ? " gewaehlt" : "") + '" data-a="dialog_wert" data-feld="auf" data-wert="' + i + '">' + esc(sp.name) + "</button>";
          });
          h += "</div>";
          if (st.saetze.length === 0) {
            h += '<div class="klein-text">Rückschläger</div><div class="zeile">';
            seiten[1 - aufSeite].spieler.forEach(function (sp, i) {
              h += '<button class="knopf' + (dl.rueck === i ? " gewaehlt" : "") + '" data-a="dialog_wert" data-feld="rueck" data-wert="' + i + '">' + esc(sp.name) + "</button>";
            });
            h += "</div>";
          } else {
            h += '<div class="hinweis">Rückschläger ist, wer ihm im Satz davor aufgeschlagen hat.</div>';
          }
        }
        h += '<div class="zeile"><button class="knopf" data-a="dialog_zu">Abbrechen</button><button class="knopf primaer" data-a="aufschlag_setzen">Übernehmen</button></div>';
      } else if (dl.typ === "ergebnis") {
        h += "<h2>Ergebnis eintragen</h2>";
        if (dl.modul === "tischtennis") {
          h += '<div class="klein-text">' + esc(dl.namen[0]) + " : " + esc(dl.namen[1]) + " (leere Sätze werden ignoriert)</div>";
          dl.saetze.forEach(function (s, i) {
            h += '<div class="zeile">Satz ' + (i + 1) + ' <input class="zahl" type="number" inputmode="numeric" min="0" data-feld="_dialog.saetze.' + i + '.0" value="' + esc(s[0]) + '"> : <input class="zahl" type="number" inputmode="numeric" min="0" data-feld="_dialog.saetze.' + i + '.1" value="' + esc(s[1]) + '"></div>';
          });
        } else {
          dl.namen.forEach(function (n, i) {
            h += '<div class="zeile"><span style="min-width:120px">' + esc(n) + '</span><input class="zahl" type="number" inputmode="numeric" min="0" max="' + dl.gewinn_legs + '" data-feld="_dialog.legs.' + i + '" value="' + esc(dl.legs[i]) + '"> Legs</div>';
          });
        }
        h += '<div class="zeile"><button class="knopf" data-a="dialog_zu">Abbrechen</button><button class="knopf primaer" data-a="ergebnis_senden">Eintragen</button></div>';
      } else if (dl.typ === "kampflos") {
        h += "<h2>Kampflos – wer gewinnt?</h2><div class=\"zeile\">";
        dl.namen.forEach(function (n, i) {
          h += '<button class="knopf" data-a="kampflos" data-sieger="' + i + '">' + esc(n) + "</button>";
        });
        h += "</div>" + zu;
      } else if (dl.typ === "partie") {
        h += this._partieDialog(dl.partie);
      } else if (dl.typ === "spieler_neu") {
        h += '<h2>Neuer Spieler</h2><input type="text" maxlength="40" style="width:100%" data-feld="_dialog.name" value="' + esc(dl.name) + '" placeholder="Name">';
        h += '<label class="schalter"><input type="checkbox" data-feld="_dialog.gast"' + (dl.gast ? " checked" : "") + '><span>Gast<br><span class="klein-text">zählt nicht in Bestenliste und Langzeitstatistik</span></span></label>';
        h += '<div class="zeile"><button class="knopf" data-a="dialog_zu">Abbrechen</button><button class="knopf primaer" data-a="spieler_anlegen">Anlegen</button></div>';
      } else if (dl.typ === "spieler_umbenennen") {
        h += '<h2>Spieler bearbeiten</h2><input type="text" maxlength="40" style="width:100%" data-feld="_dialog.name" value="' + esc(dl.name) + '">';
        h += '<label class="schalter"><input type="checkbox" data-feld="_dialog.gast"' + (dl.gast ? " checked" : "") + '><span>Gast<br><span class="klein-text">zählt nicht in Bestenliste und Langzeitstatistik</span></span></label>';
        h += '<div class="hinweis">Gilt ab dem nächsten Spiel. Bisherige Spiele bleiben, wie sie gezählt wurden.</div>';
        h += '<div class="zeile"><button class="knopf gefahr" data-a="spieler_loeschen">Löschen</button><span style="flex:1"></span><button class="knopf" data-a="dialog_zu">Abbrechen</button><button class="knopf primaer" data-a="spieler_speichern">Speichern</button></div>';
      }
      return h + "</div>";
    }

    _satzDialog(k) {
      var st = this._s.spiel.stand;
      var seiten = this._s.spiel.einstellungen.seiten;
      var punkte = st.verlauf[k] || [];
      var h = "<h2>Satz " + (k + 1) + "</h2>";
      if (!punkte.length) return h + '<p class="hinweis">Keine einzelnen Punkte erfasst.</p>';
      h += '<div class="hinweis">Falschen Punkt umdrehen oder löschen. Spätere Punkte werden neu berechnet.</div><ul class="liste">';
      var a = st.vorgabe ? st.vorgabe[0] : 0, b = st.vorgabe ? st.vorgabe[1] : 0;
      var zeilen = [];
      punkte.forEach(function (p) {
        if (p[1] === 0) a++;
        else b++;
        zeilen.push('<li><span class="haupt">' + a + ":" + b + ' <span class="klein-text">' + esc(seiten[p[1]].name) + '</span></span><button class="knopf klein" data-a="punkt_umdrehen" data-id="' + p[0] + '" data-seite="' + p[1] + '">Umdrehen</button><button class="knopf klein gefahr" data-a="punkt_loeschen" data-id="' + p[0] + '">Löschen</button></li>');
      });
      return h + zeilen.reverse().join("") + "</ul>";
    }

    // -- Turnier ------------------------------------------------------------------

    _a_turnier_neu(d) {
      var m = this._modul(d.modul);
      var optionen = {};
      m.optionen.forEach(function (o) { optionen[o.id] = o.standard; });
      this._tform = { modul: m.id, spieler: {}, gruppen: 1, ko: 2, platz3: false, angepasst: false, optionen: optionen, handicap: {} };
      this._ansicht = "turnier_neu";
      this._render();
    }

    _vorschlag(n) {
      if (n <= 6) return { gruppen: 1, ko: 2 };
      if (n <= 8) return { gruppen: 2, ko: 4 };
      return { gruppen: 3, ko: 4 };
    }

    _tformAngepasst(feld) {
      if (/gruppen|ko|platz3/.test(feld)) this._tform.angepasst = true;
    }

    _a_turnier_spieler(d) {
      var f = this._tform;
      if (f.spieler[d.id]) delete f.spieler[d.id];
      else f.spieler[d.id] = true;
      var n = Object.keys(f.spieler).length;
      if (!f.angepasst && n >= 3) {
        var v = this._vorschlag(n);
        f.gruppen = v.gruppen;
        f.ko = v.ko;
      }
      this._render();
    }

    _ansicht_turnier_neu() {
      var f = this._tform;
      if (!f) return this._ansicht_start();
      var m = this._modul(f.modul);
      var self = this;
      var n = Object.keys(f.spieler).length;
      var h = '<div class="inhalt"><h2 style="margin:4px 0 8px">' + esc(m.name) + "-Turnier</h2>";
      h += '<div class="abschnitt"><h3>Spieler (' + n + ", 3 bis 12)</h3><div>";
      (this._s.spieler || []).forEach(function (sp) {
        h += '<button class="chip' + (f.spieler[sp.id] ? " gewaehlt" : "") + '" data-a="turnier_spieler" data-id="' + esc(sp.id) + '">' + esc(sp.name) + "</button>";
      });
      h += '<button class="chip" data-a="spieler_schnell">+ Neu</button></div></div>';
      var maxG = Math.max(1, Math.min(4, Math.floor(n / 3)));
      var gruppen = [];
      for (var g = 1; g <= maxG; g++) gruppen.push(g);
      h += '<div class="abschnitt"><h3>Gruppen</h3><div class="zeile">' + this._auswahlKnoepfe("_tform.gruppen", gruppen, f.gruppen) + "</div>";
      var ko = [], koName = [];
      [[0, "Ohne"], [2, "Finale"], [4, "Halbfinale"], [8, "Viertelfinale"]].forEach(function (k) {
        if (k[0] === 0 && f.gruppen !== 1) return;
        if (k[0] && (k[0] > n || k[0] < f.gruppen)) return;
        ko.push(k[0]);
        koName.push(k[1]);
      });
      h += '<h3>K.-o.-Runde ab</h3><div class="zeile">' + this._auswahlKnoepfe("_tform.ko", ko, f.ko, koName) + "</div>";
      if (f.ko >= 4) h += '<h3>Spiel um Platz 3</h3><div class="zeile">' + this._auswahlKnoepfe("_tform.platz3", [true, false], f.platz3, ["Ja", "Nein"]) + "</div>";
      h += "</div>";
      h += f.modul === "tischtennis" ? this._optionenTT(f.optionen, "_tform.optionen", false, false) : this._optionenDart(f.optionen, "_tform.optionen");
      h += this._handicapTurnier(f);
      h += '<div class="zeile"><button class="knopf" data-a="ansicht" data-ziel="start">Abbrechen</button><button class="knopf primaer' + (n < 3 || n > 12 ? " aus" : "") + '" data-a="turnier_anlegen">Turnier anlegen und auslosen</button></div>';
      return h + "</div>";
    }

    // Handicap je Turnierspieler
    _handicapTurnier(f) {
      var self = this;
      var ids = (this._s.spieler || []).filter(function (sp) { return f.spieler[sp.id]; });
      if (!ids.length) return "";
      ids.forEach(function (sp) { f.handicap[sp.id] = f.handicap[sp.id] || {}; });
      var h = "";
      if (f.modul === "tischtennis") {
        h += '<div class="abschnitt"><h3>Handicap: Punktvorgabe je Satz</h3>';
        ids.forEach(function (sp) {
          h += '<div class="klein-text">' + esc(sp.name) + '</div><div class="zeile">' + self._auswahlKnoepfe("_tform.handicap." + sp.id + ".vorgabe", [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], f.handicap[sp.id].vorgabe || 0) + "</div>";
        });
        h += '<div class="hinweis">Je Partie zählt nur der Unterschied: Vorgabe 6 gegen 3 ergibt 3:0 zu Satzbeginn.</div></div>';
      } else if (f.modul === "dart_x01" && f.optionen.double_out) {
        h += '<div class="abschnitt"><h3>Handicap: ohne Double Out</h3><div class="zeile">';
        ids.forEach(function (sp) {
          var an = !!f.handicap[sp.id].ohne_double_out;
          h += '<button class="knopf klein' + (an ? " gewaehlt" : "") + '" data-a="setzen" data-feld-ziel="_tform.handicap.' + esc(sp.id) + '.ohne_double_out" data-wert="' + (an ? "false" : "true") + '">' + esc(sp.name) + "</button>";
        });
        h += '</div><div class="hinweis">Markierte Spieler dürfen mit jedem Feld auf 0 kommen.</div></div>';
      }
      return h;
    }

    _a_turnier_anlegen() {
      var f = this._tform;
      var self = this;
      var opt = {};
      for (var k in f.optionen) if (k !== "erster_aufschlag" && k !== "erster_aufschlaeger" && k !== "erster_rueckschlaeger" && k !== "links") opt[k] = f.optionen[k];
      this._befehl(
        "turnier_anlegen",
        {
          station: this._s.station.id,
          modul: f.modul,
          spieler: Object.keys(f.spieler),
          optionen: { gruppen: f.gruppen, ko: f.ko, platz3: f.platz3 },
          spiel_optionen: opt,
          handicap: f.handicap,
        },
        { danach: function () { self._tform = null; self._ansicht = "turnier"; self._turnierTab = "uebersicht"; } }
      );
    }

    _ansicht_turnier() {
      var t = this._s.turnier;
      if (!t) return this._ansicht_start();
      var self = this;
      var h = '<div class="inhalt">';
      if (!this._anzeige) {
        h += '<div class="zeile">';
        [["uebersicht", "Übersicht"], ["ablauf", "Ablauf"], ["tabellen", "Tabellen"], ["plan", "Spielplan"]].forEach(function (x) {
          h += '<button class="nav' + (self._turnierTab === x[0] ? " aktiv" : "") + '" data-a="turnier_tab" data-tab="' + x[0] + '">' + x[1] + "</button>";
        });
        h += "</div>";
      }
      var tab = this._anzeige ? "uebersicht" : this._turnierTab;
      if (tab === "uebersicht") h += this._turnierUebersicht(t);
      if (tab === "tabellen" || this._anzeige) h += this._turnierTabellen(t);
      if (tab === "plan") h += this._turnierPlan(t);
      if (tab === "ablauf") h += '<div class="abschnitt">' + this._ablaufHtml(t, !this._anzeige) + "</div>";
      return h + "</div>";
    }

    _a_turnier_tab(d) {
      this._turnierTab = d.tab;
      this._render();
    }

    _turnierUebersicht(t) {
      var h = '<div class="klein-text">' + esc(this._modul(t.modul).name) + " · " + t.spieler.length + " Spieler · " + t.gruppen.length + (t.gruppen.length === 1 ? " Gruppe" : " Gruppen") + " · K.-o.: " + esc(t.ko_name) + "</div>";
      var hc = t.handicap || {};
      var hcText = t.spieler.filter(function (sp) { return hc[sp.id]; }).map(function (sp) {
        var x = hc[sp.id];
        return esc(sp.name) + (x.vorgabe ? " +" + x.vorgabe : "") + (x.ohne_double_out ? " ohne DO" : "");
      });
      if (hcText.length) h += '<div class="klein-text">Handicap: ' + hcText.join(" · ") + "</div>";
      if (t.platzierung) {
        h += '<div class="naechstes" style="text-align:center"><div class="klein-text">Turnier beendet · alle Partien gespielt</div>';
        h += this._podestHtml(t.platzierung);
        if (!this._anzeige) {
          h += '<div class="zeile" style="justify-content:center"><button class="knopf primaer" data-a="turnier_befehl" data-befehl="turnier_abschliessen">Turnier abschließen</button></div>';
          h += '<div class="hinweis">Danach steht das Turnier mit Podest und Ablauf im Archiv (Statistik).</div>';
        }
        h += "</div>";
        h += '<div class="abschnitt"><h3>Ablauf</h3>' + this._ablaufHtml(t, !this._anzeige) + "</div>";
      } else {
        var p = t.partien.filter(function (x) { return x.id === t.naechste; })[0];
        if (p) {
          h += '<div class="naechstes"><div class="klein-text">' + (p.status === "laeuft" ? "Läuft gerade" : "Nächstes Spiel") + " · " + esc(p.name) + "</div>";
          h += '<div class="wer">' + esc(p.name_a) + " – " + esc(p.name_b) + "</div>";
          if (!this._anzeige) {
            if (p.status === "laeuft") h += '<button class="knopf primaer" data-a="ansicht" data-ziel="live">Zum Spiel</button>';
            else h += '<button class="knopf primaer" data-a="partie" data-id="' + p.id + '">Starten …</button>';
          }
          h += "</div>";
        }
      }
      if (!this._anzeige) {
        h += '<div class="zeile">';
        if (t.ko_startbar) h += '<button class="knopf primaer" data-a="turnier_befehl" data-befehl="turnier_ko_starten">K.-o.-Runde starten</button>';
        if (t.ko_gestartet) h += '<button class="knopf" data-a="turnier_zurueck">Zurück zur Gruppenphase</button>';
        h += '<button class="knopf gefahr" data-a="turnier_abbrechen">Turnier abbrechen</button></div>';
      }
      return h;
    }

    _turnierTabellen(t) {
      var h = "";
      var mitPunkten = t.mit_punkten;
      var einheit = t.einheit;
      t.tabellen.forEach(function (tab, gi) {
        h += '<div class="abschnitt"><h3>Gruppe ' + String.fromCharCode(65 + gi) + '</h3><div class="tabellen-wrap"><table><tr><th>#</th><th>Spieler</th><th>Sp</th><th>S</th><th>N</th><th>' + esc(einheit) + "</th>" + (mitPunkten ? "<th>Punkte</th>" : "") + "</tr>";
        tab.forEach(function (z) {
          h += "<tr><td>" + z.platz + "</td><td>" + esc(z.name) + "</td><td>" + z.spiele + "</td><td>" + z.siege + "</td><td>" + z.niederlagen + "</td><td>" + z.e_plus + ":" + z.e_minus + "</td>" + (mitPunkten ? "<td>" + z.p_plus + ":" + z.p_minus + "</td>" : "") + "</tr>";
        });
        h += "</table></div></div>";
      });
      return h;
    }

    _partieZeile(t, p) {
      var status = p.status === "beendet" ? "✓" : p.status === "laeuft" ? "▶" : p.spielbar ? "" : "·";
      var erg = p.ergebnis ? esc(p.ergebnis.text) : "";
      var a = p.name_a || "?", b = p.name_b || "?";
      if (p.ergebnis) {
        if (p.ergebnis.sieger === "a") a = "<b>" + esc(a) + "</b>";
        else a = esc(a);
        if (p.ergebnis.sieger === "b") b = "<b>" + esc(b) + "</b>";
        else b = esc(b);
      } else {
        a = esc(a);
        b = esc(b);
      }
      return (
        '<div class="partie' + (p.status === "laeuft" ? " laeuft" : "") + (p.id === t.naechste ? " naechste" : "") + '" ' + (this._anzeige ? "" : 'data-a="partie" data-id="' + p.id + '"') + ">" +
        '<span class="nr">' + p.nr + "</span><span class=\"wer\">" + a + " – " + b + '<br><span class="klein-text">' + esc(p.name) + "</span></span>" +
        '<span class="erg">' + erg + " " + status + "</span></div>"
      );
    }

    _turnierPlan(t) {
      var self = this;
      return t.partien.map(function (p) { return self._partieZeile(t, p); }).join("");
    }

    // Name eines noch offenen Platzes im K.-o.-Baum, z. B. „Sieger Halbfinale 1“
    _quelleName(t, q) {
      if (!q) return "?";
      var p = t.partien.filter(function (x) { return x.id === q.partie; })[0];
      return (q.typ === "sieger" ? "Sieger " : "Verlierer ") + (p ? p.name : "?");
    }

    // Ablaufdiagramm: Gruppen → K.-o.-Runden → Sieger
    _ablaufHtml(t, klickbar) {
      var self = this;
      var weiter = {};
      t.partien.forEach(function (p) {
        if (p.phase === "ko" && p.runde !== "P3") {
          if (p.a) weiter[p.a] = true;
          if (p.b) weiter[p.b] = true;
        }
      });
      var spalte = function (titel, inhalt) {
        return '<div class="ab-spalte"><h4>' + titel + '</h4><div class="ab-inhalt">' + inhalt + "</div></div>";
      };
      var pfeil = '<div class="ab-pfeil">→</div>';
      var partieBox = function (p) {
        var e = p.ergebnis;
        var na = esc(p.name_a || self._quelleName(t, p.quelle_a)), nb = esc(p.name_b || self._quelleName(t, p.quelle_b));
        if (e && e.sieger === "a") na = '<span class="s">' + na + "</span>";
        if (e && e.sieger === "b") nb = '<span class="s">' + nb + "</span>";
        var cls = p.status === "beendet" ? " fertig" : p.status === "laeuft" ? " aktiv" : "";
        var zusatz = e ? '<br><span class="klein-text">' + esc(e.text) + "</span>" : p.status === "laeuft" ? '<br><span class="klein-text">läuft</span>' : "";
        var tag = klickbar ? "button" : "div";
        return "<" + tag + ' class="ab-box' + cls + '"' + (klickbar ? ' data-a="partie" data-id="' + p.id + '"' : "") + ">" + na + "<br>" + nb + zusatz + "</" + tag + ">";
      };
      var h = '<div class="ablauf">';
      var gruppen = "";
      t.tabellen.forEach(function (tab, gi) {
        var gp = t.partien.filter(function (p) { return p.phase === "gruppe" && p.gruppe === gi; });
        var fertig = gp.filter(function (p) { return p.status === "beendet"; }).length;
        var cls = fertig === gp.length ? " fertig" : fertig || gp.some(function (p) { return p.status === "laeuft"; }) ? " aktiv" : "";
        gruppen += '<div class="ab-box' + cls + '"><div class="ab-kopf"><span>Gruppe ' + String.fromCharCode(65 + gi) + '</span><span class="klein-text">' + fertig + "/" + gp.length + "</span></div>";
        tab.forEach(function (z) {
          gruppen += '<div class="ab-zeile' + (weiter[z.spieler] ? " weiter" : "") + '"><span>' + z.platz + ". " + esc(z.name) + "</span><span>" + z.siege + " S</span></div>";
        });
        gruppen += "</div>";
      });
      h += spalte("Gruppenphase", gruppen);
      var p3 = t.partien.filter(function (p) { return p.runde === "P3"; });
      var mitKo = t.optionen && t.optionen.ko;
      if (mitKo && !t.partien.some(function (p) { return p.phase === "ko"; })) {
        h += pfeil + spalte("K.-o.-Runde", '<div class="ab-box">Beginnt nach der Gruppenphase</div>');
      }
      [["VF", "Viertelfinale"], ["HF", "Halbfinale"], ["F", "Finale"]].forEach(function (r) {
        var ps = t.partien.filter(function (p) { return p.runde === r[0]; });
        if (!ps.length) return;
        var inhalt = ps.map(partieBox).join("");
        if (r[0] === "F" && p3.length) inhalt += '<div class="ab-legende">Spiel um Platz 3</div>' + p3.map(partieBox).join("");
        h += pfeil + spalte(r[1], inhalt);
      });
      var erste = (t.platzierung || []).filter(function (p) { return p.platz === 1; }).map(function (p) { return esc(p.name); });
      h += pfeil + spalte("Sieger", '<div class="ab-box ab-ziel' + (erste.length ? " fertig" : "") + '">🏆<br>' + (erste.length ? erste.join(", ") : "?") + "</div>");
      h += "</div>";
      if (Object.keys(weiter).length) h += '<div class="ab-legende">Blau: in die K.-o.-Runde eingezogen</div>';
      return h;
    }

    // Siegerpodest mit den Plätzen 1–3, darunter die übrigen Plätze
    _podestHtml(platzierung) {
      var nachPlatz = {};
      platzierung.forEach(function (p) { (nachPlatz[p.platz] = nachPlatz[p.platz] || []).push(p.name); });
      var h = '<div class="podest">';
      [[2, "🥈", "p2"], [1, "🥇", "p1"], [3, "🥉", "p3"]].forEach(function (s) {
        var namen = nachPlatz[s[0]];
        if (!namen) return;
        h += '<div class="stufe ' + s[2] + '"><div class="pname">' + esc(namen.join(", ")) + '</div><div class="pblock"><span class="medaille">' + s[1] + '</span><span class="pzahl">' + s[0] + "</span></div></div>";
      });
      h += "</div>";
      var rest = platzierung.filter(function (p) { return p.platz > 3; });
      if (rest.length) h += '<div class="klein-text" style="text-align:center">' + rest.map(function (p) { return p.platz + ". " + esc(p.name); }).join(" · ") + "</div>";
      return h;
    }

    // Was im Turnier nach der laufenden Partie kommt
    _danachHtml(spiel) {
      var t = this._s.turnier;
      if (!t || !spiel.kontext || spiel.kontext.turnier !== t.id) return "";
      var offen = t.partien.filter(function (p) { return p.status === "offen"; }).sort(function (a, b) { return a.nr - b.nr; });
      var p = offen.filter(function (x) { return x.spielbar; })[0] || offen[0];
      var text;
      if (p) text = "<b>" + esc(p.name_a || this._quelleName(t, p.quelle_a)) + " – " + esc(p.name_b || this._quelleName(t, p.quelle_b)) + "</b> · " + esc(p.name);
      else if (t.optionen.ko && !t.ko_gestartet) text = "<b>K.-o.-Runde</b>";
      else text = "<b>Siegerehrung 🏆</b>";
      return '<span class="danach">Danach: ' + text + "</span>";
    }

    _a_partie(d) {
      this._dialog = { typ: "partie", partie: d.id, aufschlag: 0 };
      this._render();
    }

    _partieDialog(pid) {
      var t = this._s.turnier;
      var p = t.partien.filter(function (x) { return x.id === pid; })[0];
      if (!p) return "Partie nicht gefunden";
      var h = "<h2>" + esc(p.name_a || "?") + " – " + esc(p.name_b || "?") + '</h2><div class="klein-text">' + esc(p.name) + (p.ergebnis ? " · " + esc(p.ergebnis.text) : "") + "</div>";
      if (p.status === "laeuft") {
        h += '<div class="zeile"><button class="knopf primaer" data-a="ansicht" data-ziel="live">Zum Spiel</button></div>';
      } else if (p.spielbar) {
        if (t.modul === "tischtennis") {
          h += '<div class="klein-text" style="margin-top:8px">Erster Aufschlag</div><div class="zeile">';
          h += '<button class="knopf' + (this._dialog.aufschlag === 0 ? " gewaehlt" : "") + '" data-a="dialog_wert" data-feld="aufschlag" data-wert="0">' + esc(p.name_a) + "</button>";
          h += '<button class="knopf' + (this._dialog.aufschlag === 1 ? " gewaehlt" : "") + '" data-a="dialog_wert" data-feld="aufschlag" data-wert="1">' + esc(p.name_b) + "</button></div>";
        }
        h += '<div class="zeile"><button class="knopf primaer" data-a="partie_starten" data-id="' + p.id + '">Live zählen</button></div>';
      }
      if (p.a && p.b && p.status !== "laeuft") {
        if (p.gesperrt) {
          h += '<div class="hinweis">Ergebnis gesperrt' + (p.phase === "gruppe" ? " (K.-o.-Runde läuft)." : " (Folgespiel hat begonnen).") + "</div>";
        } else {
          h += '<div class="zeile"><button class="knopf" data-a="partie_ergebnis" data-id="' + p.id + '">' + (p.ergebnis ? "Ergebnis korrigieren" : "Ergebnis eintragen") + "</button>";
          h += '<button class="knopf" data-a="partie_kampflos" data-id="' + p.id + '">Kampflos</button></div>';
        }
      }
      return h + '<button class="knopf" data-a="dialog_zu">Schließen</button>';
    }

    _a_partie_starten(d) {
      var t = this._s.turnier;
      var self = this;
      var optionen = t.modul === "tischtennis" ? { erster_aufschlag: this._dialog.aufschlag } : {};
      this._befehl("turnier_partie_starten", { turnier: t.id, partie: d.id, revision: t.revision, optionen: optionen }, { danach: function () { self._dialog = null; self._ansicht = "auto"; } });
    }

    _a_partie_ergebnis(d) {
      var t = this._s.turnier;
      var p = t.partien.filter(function (x) { return x.id === d.id; })[0];
      this._dialog = this._ergebnisDialogNeu(t.modul, [p.name_a, p.name_b], t.spiel_optionen, p.id);
      this._render();
    }

    _a_partie_kampflos(d) {
      var t = this._s.turnier;
      var p = t.partien.filter(function (x) { return x.id === d.id; })[0];
      this._dialog = { typ: "kampflos", namen: [p.name_a, p.name_b], partie: p.id };
      this._render();
    }

    _a_turnier_befehl(d) {
      var t = this._s.turnier;
      var self = this;
      this._befehl(d.befehl, { turnier: t.id, revision: t.revision }, { danach: function () { if (d.befehl === "turnier_abschliessen") self._ansicht = "auto"; } });
    }

    _a_turnier_zurueck() {
      var self = this;
      var t = this._s.turnier;
      this._dialog = {
        typ: "frage",
        titel: "Zurück zur Gruppenphase?",
        text: "Die K.-o.-Runde wird mit allen Ergebnissen verworfen.",
        ja: function () {
          self._dialog = null;
          self._befehl("turnier_zurueck", { turnier: t.id, revision: self._s.turnier.revision, bestaetigt: true });
        },
      };
      this._render();
    }

    _a_turnier_abbrechen() {
      var self = this;
      var t = this._s.turnier;
      this._dialog = {
        typ: "frage",
        titel: "Turnier abbrechen?",
        text: "Das Turnier wird verworfen. Bereits gespielte Partien bleiben im Archiv.",
        ja: function () {
          self._dialog = null;
          self._befehl("turnier_abbrechen", { turnier: t.id, revision: self._s.turnier.revision, bestaetigt: true }, { danach: function () { self._ansicht = "auto"; } });
        },
      };
      this._render();
    }

    // -- Archiv und Bestenliste ------------------------------------------------

    _archivLaden() {
      var self = this;
      var conn = this._hass.connection;
      var liste = this._module();
      var modul = this._archivModul && liste.some(function (m) { return m.id === this._archivModul; }, this) ? this._archivModul : liste[0] && liste[0].id;
      this._archivModul = modul;
      this._archiv = null;
      var p;
      if (this._archivArt === "beste") p = conn.sendMessagePromise({ type: "game_assistant/bestenliste", modul: modul });
      else p = conn.sendMessagePromise({ type: "game_assistant/archiv", art: this._archivArt, modul: modul, anzahl: 100 });
      p.then(
        function (r) { self._archiv = r; self._render(); },
        function (e) { self._toast("Archiv nicht ladbar: " + ((e && e.message) || e)); }
      );
    }

    _a_archiv_turnier(d) {
      this._archivTurnier = d.id || null;
      this._render();
    }

    _a_archiv_art(d) {
      this._archivArt = d.art;
      this._archivTurnier = null;
      this._archivLaden();
      this._render();
    }

    _a_archiv_modul(d) {
      this._archivModul = d.modul;
      this._archivTurnier = null;
      this._archivLaden();
      this._render();
    }

    _ansicht_archiv() {
      var self = this;
      if (this._archivTurnier && this._archiv && this._archivArt === "turniere") {
        var te = (this._archiv.eintraege || []).filter(function (x) { return x.id === self._archivTurnier; })[0];
        if (te) {
          var g = '<div class="inhalt"><div class="zeile"><button class="knopf" data-a="archiv_turnier">← Zurück</button></div>';
          g += '<h2 style="margin:4px 0">' + esc(te.modul_name) + '-Turnier</h2><div class="klein-text">' + datum(te.ende) + " · " + te.spieler.length + " Spieler</div>";
          g += this._podestHtml(te.platzierung);
          if (te.ablauf) g += '<div class="abschnitt"><h3>Ablauf</h3>' + this._ablaufHtml({ optionen: te.ablauf.optionen, tabellen: te.ablauf.tabellen, partien: te.ablauf.partien, platzierung: te.platzierung }, false) + "</div>";
          return g + "</div>";
        }
      }
      var h = '<div class="inhalt"><div class="zeile">';
      [["spiele", "Spiele"], ["turniere", "Turniere"], ["beste", "Bestenliste"]].forEach(function (x) {
        h += '<button class="nav' + (self._archivArt === x[0] ? " aktiv" : "") + '" data-a="archiv_art" data-art="' + x[0] + '">' + x[1] + "</button>";
      });
      h += '</div><div class="zeile">';
      this._module().forEach(function (m) {
        h += '<button class="chip' + (self._archivModul === m.id ? " gewaehlt" : "") + '" data-a="archiv_modul" data-modul="' + esc(m.id) + '">' + esc(m.name) + "</button>";
      });
      h += "</div>";
      var a = this._archiv;
      if (!a) return h + '<div class="hinweis">Lade …</div></div>';
      if (this._archivArt === "beste") {
        var dart = this._archivModul === "dart_x01";
        h += '<div class="tabellen-wrap"><table><tr><th>#</th><th>Spieler</th><th>Spiele</th><th>Siege</th><th>%</th><th>Turniere</th>' + (dart ? "<th>Ø</th><th>Bester Ø</th><th>Finish</th>" : "") + "</tr>";
        a.liste.forEach(function (z, i) {
          h += "<tr><td>" + (i + 1) + "</td><td>" + esc(z.name) + "</td><td>" + z.spiele + "</td><td>" + z.siege + "</td><td>" + z.quote + "</td><td>" + z.turniersiege + "</td>" + (dart ? "<td>" + (z.average === null ? "–" : z.average.toFixed(1)) + "</td><td>" + z.bester_average.toFixed(1) + "</td><td>" + (z.hoechstes_finish || "–") + "</td>" : "") + "</tr>";
        });
        if (!a.liste.length) h += '<tr><td colspan="9">Noch keine Spiele.</td></tr>';
        return h + "</table></div></div>";
      }
      if (!a.eintraege.length) return h + '<div class="hinweis">Noch keine Einträge.</div></div>';
      h += '<ul class="liste">';
      a.eintraege.forEach(function (e) {
        if (self._archivArt === "turniere") {
          h += '<li><span class="haupt">' + e.platzierung.slice(0, 3).map(function (p) { return p.platz + ". " + esc(p.name); }).join(", ") + '<br><span class="klein-text">' + datum(e.ende) + " · " + e.spieler.length + ' Spieler</span></span><button class="knopf klein" data-a="archiv_turnier" data-id="' + esc(e.id) + '">Ansehen</button></li>';
        } else {
          h += '<li><span class="haupt">' + self._ergebnisZeile(e) + '<br><span class="klein-text">' + datum(e.ende) + (e.partie_name ? " · " + esc(e.partie_name) : "") + "</span></span></li>";
        }
      });
      return h + "</ul></div>";
    }

    // -- Spieler -----------------------------------------------------------------

    _ansicht_spieler() {
      var h = '<div class="inhalt"><ul class="liste">';
      (this._s.spieler || []).forEach(function (sp) {
        h += '<li><span class="haupt">' + esc(sp.name) + (sp.gast ? ' <span class="marke">Gast</span>' : "") + '</span><button class="knopf klein" data-a="spieler_bearbeiten" data-id="' + esc(sp.id) + '">Ändern</button></li>';
      });
      h += '</ul><div class="zeile"><button class="knopf primaer" data-a="spieler_schnell">+ Neuer Spieler</button></div>';
      var t = this._s.taster;
      if (t) {
        h += '<div class="abschnitt"><h3>Testanzeige Taster</h3><div class="hinweis">' + esc(t.taster || t.entity_id || "Taster") + " · " + esc(t.tischende) + " · " + uhrzeit(t.zeit) + " · " + esc(t.grund) + "</div></div>";
      }
      return h + "</div>";
    }

    _a_spieler_schnell() {
      // Neue Spieler sind zunächst Gäste; die Stammspieler kommen aus den HA-Personen
      this._dialog = { typ: "spieler_neu", name: "", gast: true };
      this._render();
      var el = this.shadowRoot.querySelector('input[data-feld="_dialog.name"]');
      if (el) el.focus();
    }

    _a_spieler_anlegen() {
      var self = this;
      var name = (this._dialog.name || "").trim();
      if (!name) return;
      this._befehl("spieler_anlegen", { name: name, gast: !!this._dialog.gast }, { danach: function () { self._dialog = null; } });
    }

    _a_spieler_bearbeiten(d) {
      var sp = (this._s.spieler || []).filter(function (x) { return x.id === d.id; })[0] || {};
      this._dialog = { typ: "spieler_umbenennen", id: d.id, name: this._name(d.id), gast: !!sp.gast };
      this._render();
    }

    _a_spieler_speichern() {
      var self = this;
      this._befehl("spieler_umbenennen", { id: this._dialog.id, name: this._dialog.name, gast: !!this._dialog.gast }, { danach: function () { self._dialog = null; } });
    }

    _a_spieler_loeschen() {
      var self = this;
      var id = this._dialog.id;
      this._dialog = {
        typ: "frage",
        titel: "Spieler löschen?",
        text: this._name(id) + " wird aus der Spielerliste entfernt. Archiv und Bestenliste behalten den Namen.",
        ja: function () {
          self._dialog = null;
          self._befehl("spieler_loeschen", { id: id });
        },
      };
      this._render();
    }
  }

  if (!customElements.get("game-assistant-card")) {
    customElements.define("game-assistant-card", GameAssistantCard);
    window.customCards = window.customCards || [];
    window.customCards.push({
      type: "game-assistant-card",
      name: "Game Assistant",
      description: "Live-Zählung und Turniere (Tischtennis, Dart)",
    });
    console.info("%c GAME-ASSISTANT-CARD %c " + KARTEN_VERSION + " ", "background:#03a9f4;color:#fff", "background:#555;color:#fff");
  }
})();
