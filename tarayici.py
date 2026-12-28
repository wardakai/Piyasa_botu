# -*- coding: utf-8 -*-
"""Kripto (Binance), ABD Borsası ve BIST için ücretsiz bulut (GitHub Actions)
tarama, teknik puanlama ve mobil bildirim motoru.

Ürettiği çıktılar:
- docs/data.json : Android PWA arayüzünün okuduğu güncel sinyaller
- state.json     : Aynı sinyali tekrar göndermemek için bekleme (cooldown) kaydı
- ntfy / Telegram: İsteğe bağlı anlık telefon push bildirimleri

Not: Tüm sinyaller yalnızca teknik analiz tabanlı karar destek amaçlıdır,
yatırım tavsiyesi veya kesin getiri vaadi değildir.
"""
from __future__ import annotations

import json
import math
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import requests

KOK = Path(__file__).resolve().parent
DATA_YOLU = KOK / "docs" / "data.json"
STATE_YOLU = KOK / "state.json"

# Ayarlar (GitHub Secrets veya ortam değişkenleriyle ezilebilir)
MIN_SKOR_BILDIRIM = int(os.getenv("MIN_SKOR_BILDIRIM", "7"))
COOLDOWN_SAAT = int(os.getenv("COOLDOWN_SAAT", "3"))
KRIPTO_MIN_HACIM_USD = float(os.getenv("KRIPTO_MIN_HACIM_USD", "10000000"))  # 10M USDT
KRIPTO_MAKS_SEMBOL = int(os.getenv("KRIPTO_MAKS_SEMBOL", "80"))
NTFY_TOPIC = os.getenv("NTFY_TOPIC", "").strip()
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

# Geniş ve likit BIST sembol havuzu (rate limit dostu toplu indirme)
BIST_SEMBOL = [
    "AEFES.IS", "AGHOL.IS", "AKBNK.IS", "AKCNS.IS", "AKFGY.IS", "AKFYE.IS", "AKSA.IS", "AKSEN.IS",
    "ALARK.IS", "ALFAS.IS", "ARCLK.IS", "ASELS.IS", "ASTOR.IS", "BERA.IS", "BIMAS.IS", "BRSAN.IS",
    "BRYAT.IS", "BUCIM.IS", "CCOLA.IS", "CIMSA.IS", "CWENE.IS", "DOAS.IS", "DOHOL.IS", "ECILC.IS",
    "ECZYT.IS", "EGEEN.IS", "EKGYO.IS", "ENJSA.IS", "ENKAI.IS", "EREGL.IS", "EUPWR.IS", "FROTO.IS",
    "GARAN.IS", "GESAN.IS", "GUBRF.IS", "HALKB.IS", "HEKTS.IS", "ISCTR.IS", "ISGYO.IS", "ISMEN.IS",
    "IZMDC.IS", "KARSN.IS", "KCAER.IS", "KCHOL.IS", "KONTR.IS", "KONYA.IS", "KOZAA.IS", "KOZAL.IS",
    "KRDMD.IS", "MAVI.IS", "MGROS.IS", "MIATK.IS", "ODAS.IS", "OTKAR.IS", "OYAKC.IS", "PETKM.IS",
    "PGSUS.IS", "REEDR.IS", "SAHOL.IS", "SASA.IS", "SDTTR.IS", "SISE.IS", "SKBNK.IS", "SMRTG.IS",
    "SOKM.IS", "TABGD.IS", "TAVHL.IS", "TCELL.IS", "THYAO.IS", "TKFEN.IS", "TOASO.IS", "TSKB.IS",
    "TTKOM.IS", "TTRAK.IS", "TUKAS.IS", "TUPRS.IS", "ULKER.IS", "VAKBN.IS", "VESBE.IS", "VESTL.IS",
    "YEOTK.IS", "YKBNK.IS", "ZOREN.IS",
]

# Geniş ve likit ABD borsası sembol havuzu (S&P/Nasdaq liderleri + popüler ETF'ler)
ABD_SEMBOL = [
    "AAPL", "MSFT", "NVDA", "AMZN", "META", "GOOGL", "TSLA", "BRK-B", "AVGO", "LLY",
    "JPM", "V", "UNH", "XOM", "MA", "JNJ", "WMT", "PG", "HD", "COST",
    "ORCL", "MRK", "ABBV", "BAC", "CVX", "KO", "CRM", "AMD", "PEP", "NFLX",
    "TMO", "LIN", "ADBE", "ACN", "CSCO", "DIS", "ABT", "MCD", "WFC", "TXN",
    "INTC", "INTU", "QCOM", "VZ", "AMAT", "IBM", "PM", "GE", "CAT", "UBER",
    "PLTR", "COIN", "SOFI", "RIVN", "NIO", "MU", "ARM", "SMCI", "PANW", "CRWD",
    "NOW", "SNOW", "SHOP", "PYPL", "SQ", "ROKU", "DKNG", "MARA", "MSTR", "SPY",
    "QQQ", "IWM", "DIA", "TLT", "GLD", "SLV", "SOXL", "TQQQ", "ARKK", "XLF",
]


def guvenli_sayi(val: Any, hane: int = 2) -> float | None:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, hane)
    except Exception:
        return None


def hesapla_gostergeler(df: pd.DataFrame) -> dict[str, Any] | None:
    """OHLCV DataFrame üzerinden EMA, RSI, MACD, Hacim ve ATR hesaplar."""
    if df is None or len(df) < 60:
        return None

    close = df["Close"].astype(float)
    high = df["High"].astype(float)
    low = df["Low"].astype(float)
    vol = df["Volume"].astype(float)

    ema20 = close.ewm(span=20, adjust=False).mean()
    ema50 = close.ewm(span=50, adjust=False).mean()
    ema12 = close.ewm(span=12, adjust=False).mean()
    ema26 = close.ewm(span=26, adjust=False).mean()
    macd = ema12 - ema26
    macd_signal = macd.ewm(span=9, adjust=False).mean()

    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    rsi = 100 - (100 / (1 + rs))

    prev_close = close.shift(1)
    tr = pd.concat(
        [(high - low), (high - prev_close).abs(), (low - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    atr14 = tr.rolling(14).mean()

    vol_ort = vol.rolling(20).mean().iloc[-1]
    son_vol = vol.iloc[-1]
    hacim_orani = float(son_vol / vol_ort) if vol_ort and vol_ort > 0 else 1.0

    son_fiyat = float(close.iloc[-1])
    onceki_fiyat = float(close.iloc[-2]) if len(close) >= 2 else son_fiyat
    degisim_yuzde = ((son_fiyat - onceki_fiyat) / onceki_fiyat * 100.0) if onceki_fiyat else 0.0

    e20 = float(ema20.iloc[-1])
    e50 = float(ema50.iloc[-1])
    e20_prev = float(ema20.iloc[-2])
    e50_prev = float(ema50.iloc[-2])
    m_now = float(macd.iloc[-1])
    ms_now = float(macd_signal.iloc[-1])
    m_prev = float(macd.iloc[-2])
    ms_prev = float(macd_signal.iloc[-2])
    r_now = float(rsi.iloc[-1]) if not math.isnan(rsi.iloc[-1]) else 50.0
    atr_val = float(atr14.iloc[-1]) if not math.isnan(atr14.iloc[-1]) else son_fiyat * 0.02

    # Puanlama (0..10 arası AL gücü, 0..10 arası SAT gücü)
    al_puan = 0
    sat_puan = 0
    gerekceler: list[str] = []

    if e20 > e50:
        al_puan += 2
        if e20_prev <= e50_prev:
            al_puan += 1
            gerekceler.append("EMA20/50 yukarı kesişimi")
        else:
            gerekceler.append("EMA20 > EMA50 yükseliş trendi")
    elif e20 < e50:
        sat_puan += 2
        if e20_prev >= e50_prev:
            sat_puan += 1
            gerekceler.append("EMA20/50 aşağı kesişimi")
        else:
            gerekceler.append("EMA20 < EMA50 düşüş trendi")

    if son_fiyat > e20:
        al_puan += 1
    else:
        sat_puan += 1

    if m_now > ms_now:
        al_puan += 2
        if m_prev <= ms_prev:
            al_puan += 1
            gerekceler.append("MACD yukarı kesti")
        else:
            gerekceler.append("MACD pozitif")
    else:
        sat_puan += 2
        if m_prev >= ms_prev:
            sat_puan += 1
            gerekceler.append("MACD aşağı kesti")
        else:
            gerekceler.append("MACD negatif")

    if r_now < 35:
        al_puan += 2
        gerekceler.append(f"RSI aşırı satım ({r_now:.1f})")
    elif 45 <= r_now <= 65 and e20 > e50:
        al_puan += 1
        gerekceler.append(f"RSI sağlıklı momentum ({r_now:.1f})")
    elif r_now > 70:
        sat_puan += 2
        gerekceler.append(f"RSI aşırı alım ({r_now:.1f})")
    elif 35 <= r_now <= 55 and e20 < e50:
        sat_puan += 1

    if hacim_orani >= 1.5:
        if son_fiyat >= onceki_fiyat:
            al_puan += 1
            gerekceler.append(f"Hacim artışı ({hacim_orani:.1f}x)")
        else:
            sat_puan += 1
            gerekceler.append(f"Satış hacmi yüksek ({hacim_orani:.1f}x)")

    if al_puan >= sat_puan + 2:
        yon = "AL"
        skor = min(10, al_puan)
        etiket = "GÜÇLÜ AL" if skor >= 8 else "İZLE (AL)"
        stop_loss = son_fiyat - 1.5 * atr_val
        hedef = son_fiyat + 2.5 * atr_val
    elif sat_puan >= al_puan + 2:
        yon = "SAT"
        skor = min(10, sat_puan)
        etiket = "GÜÇLÜ SAT" if skor >= 8 else "İZLE (SAT)"
        stop_loss = son_fiyat + 1.5 * atr_val
        hedef = son_fiyat - 2.5 * atr_val
    else:
        return None  # Nötr sinyalleri gürültü azaltmak için ele

    ondalik = 4 if son_fiyat < 1 else (3 if son_fiyat < 10 else 2)
    return {
        "fiyat": guvenli_sayi(son_fiyat, ondalik),
        "degisim_yuzde": guvenli_sayi(degisim_yuzde, 2),
        "yon": yon,
        "etiket": etiket,
        "skor": skor,
        "rsi": guvenli_sayi(r_now, 1),
        "ema20": guvenli_sayi(e20, ondalik),
        "ema50": guvenli_sayi(e50, ondalik),
        "macd": guvenli_sayi(m_now, ondalik + 1),
        "hacim_orani": guvenli_sayi(hacim_orani, 2),
        "stop_loss": guvenli_sayi(stop_loss, ondalik),
        "hedef": guvenli_sayi(hedef, ondalik),
        "gerekce": " • ".join(gerekceler[:3]),
    }


def kripto_tara() -> list[dict[str, Any]]:
    """Binance'teki TÜM aktif USDT paritelerini hacim ön filtresiyle tarar."""
    sonuclar: list[dict[str, Any]] = []
    session = requests.Session()
    session.headers.update({"User-Agent": "piyasa-botu/1.0"})

    try:
        r = session.get("https://data-api.binance.vision/api/v3/ticker/24hr", timeout=20)
        r.raise_for_status()
        tum = r.json()
    except Exception as e:
        print(f"[KRIPTO] Ticker listesi alınamadı: {e}")
        return sonuclar

    # Stabil pariteleri ve kaldıraçlı tokenları hariç tut
    haric = ("USDCUSDT", "FDUSDUSDT", "TUSDUSDT", "BUSDUSDT", "DAIUSDT", "USDPUSDT", "EURUSDT")
    adaylar = []
    for item in tum:
        sym = item.get("symbol", "")
        if not sym.endswith("USDT") or sym in haric:
            continue
        if any(tag in sym for tag in ("UPUSDT", "DOWNUSDT", "BULLUSDT", "BEARUSDT")):
            continue
        try:
            qvol = float(item.get("quoteVolume", 0))
        except Exception:
            continue
        if qvol >= KRIPTO_MIN_HACIM_USD:
            adaylar.append((sym, qvol))

    adaylar.sort(key=lambda x: x[1], reverse=True)
    secilen = [s for s, _ in adaylar[:KRIPTO_MAKS_SEMBOL]]
    print(f"[KRIPTO] {len(tum)} pariteden likit {len(secilen)} USDT çifti taranıyor...")

    vadeler = [("Kısa Vade", "1h"), ("Orta Vade", "4h")]
    for sym in secilen:
        for vade_ad, interval in vadeler:
            try:
                resp = session.get(
                    "https://data-api.binance.vision/api/v3/klines",
                    params={"symbol": sym, "interval": interval, "limit": 120},
                    timeout=12,
                )
                if resp.status_code != 200:
                    continue
                veri = resp.json()
                if not isinstance(veri, list) or len(veri) < 60:
                    continue
                df = pd.DataFrame(
                    veri,
                    columns=[
                        "open_time", "Open", "High", "Low", "Close", "Volume",
                        "close_time", "qav", "trades", "tbbav", "tbqav", "ignore",
                    ],
                )
                for col in ("Open", "High", "Low", "Close", "Volume"):
                    df[col] = df[col].astype(float)
                analiz = hesapla_gostergeler(df)
                if analiz:
                    sonuclar.append({
                        "sembol": sym,
                        "piyasa": "Kripto",
                        "vade": vade_ad,
                        "periyot": interval,
                        "para_birimi": "USDT",
                        **analiz,
                    })
                time.sleep(0.06)
            except Exception:
                continue
    return sonuclar


def borsa_tara(semboller: list[str], piyasa_ad: str, para_birimi: str) -> list[dict[str, Any]]:
    """yfinance toplu indirme ile BIST veya ABD hisselerini tarar."""
    import yfinance as yf

    sonuclar: list[dict[str, Any]] = []
    vadeler = [
        ("Kısa Vade", "1h", "30d"),
        ("Orta Vade", "1d", "1y"),
    ]
    print(f"[{piyasa_ad.upper()}] {len(semboller)} hisse taranıyor...")

    parca_boyutu = 40
    for vade_ad, interval, period in vadeler:
        for i in range(0, len(semboller), parca_boyutu):
            grup = semboller[i:i + parca_boyutu]
            try:
                data = yf.download(
                    grup,
                    period=period,
                    interval=interval,
                    group_by="ticker",
                    auto_adjust=True,
                    progress=False,
                    threads=True,
                )
            except Exception as e:
                print(f"[{piyasa_ad}] İndirme hatası ({vade_ad}): {e}")
                continue

            if data is None or data.empty:
                continue

            for sym in grup:
                try:
                    if isinstance(data.columns, pd.MultiIndex):
                        if sym not in data.columns.get_level_values(0):
                            continue
                        df = data[sym].dropna(how="all")
                    else:
                        df = data.dropna(how="all")
                    if df.empty or len(df) < 60:
                        continue
                    analiz = hesapla_gostergeler(df)
                    if analiz:
                        gorunen = sym.replace(".IS", "") if piyasa_ad == "BIST" else sym
                        sonuclar.append({
                            "sembol": gorunen,
                            "piyasa": piyasa_ad,
                            "vade": vade_ad,
                            "periyot": interval,
                            "para_birimi": para_birimi,
                            **analiz,
                        })
                except Exception:
                    continue
    return sonuclar


def state_yukle() -> dict[str, str]:
    if STATE_YOLU.exists():
        try:
            return json.loads(STATE_YOLU.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def state_kaydet(state: dict[str, str]) -> None:
    STATE_YOLU.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def bildirim_gonder(baslik: str, govde: str) -> None:
    if NTFY_TOPIC:
        try:
            requests.post(
                f"https://ntfy.sh/{NTFY_TOPIC}",
                data=govde.encode("utf-8"),
                headers={"Title": baslik.encode("utf-8")},
                timeout=10,
            )
        except Exception as e:
            print(f"[NTFY] Bildirim hatası: {e}")

    if TELEGRAM_TOKEN and TELEGRAM_CHAT_ID:
        try:
            requests.post(
                f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
                json={"chat_id": TELEGRAM_CHAT_ID, "text": f"{baslik}\n\n{govde}"},
                timeout=10,
            )
        except Exception as e:
            print(f"[TELEGRAM] Bildirim hatası: {e}")


def main() -> None:
    baslama = datetime.now(timezone.utc)
    tum_sinyaller: list[dict[str, Any]] = []
    tum_sinyaller.extend(kripto_tara())
    tum_sinyaller.extend(borsa_tara(BIST_SEMBOL, "BIST", "TRY"))
    tum_sinyaller.extend(borsa_tara(ABD_SEMBOL, "ABD", "USD"))

    tum_sinyaller.sort(key=lambda x: (x["skor"], abs(x["degisim_yuzde"] or 0)), reverse=True)

    # JSON çıktısını PWA için kaydet
    DATA_YOLU.parent.mkdir(parents=True, exist_ok=True)
    ozet = {
        "guncellenme_utc": baslama.strftime("%Y-%m-%d %H:%M UTC"),
        "toplam_sinyal": len(tum_sinyaller),
        "sayim": {
            "Kripto": sum(1 for x in tum_sinyaller if x["piyasa"] == "Kripto"),
            "ABD": sum(1 for x in tum_sinyaller if x["piyasa"] == "ABD"),
            "BIST": sum(1 for x in tum_sinyaller if x["piyasa"] == "BIST"),
        },
        "sinyaller": tum_sinyaller[:250],
    }
    DATA_YOLU.write_text(json.dumps(ozet, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[TAMAM] {len(tum_sinyaller)} sinyal docs/data.json dosyasına yazıldı.")

    # Yüksek puanlı yeni sinyaller için cooldown kontrollü bildirim
    state = state_yukle()
    yeni_uyarilar = []
    sinir_zaman = baslama - timedelta(hours=COOLDOWN_SAAT)

    for s in tum_sinyaller:
        if s["skor"] < MIN_SKOR_BILDIRIM:
            continue
        anahtar = f"{s['piyasa']}|{s['sembol']}|{s['vade']}|{s['yon']}"
        onceki = state.get(anahtar)
        if onceki:
            try:
                onceki_dt = datetime.fromisoformat(onceki)
                if onceki_dt > sinir_zaman:
                    continue
            except Exception:
                pass
        yeni_uyarilar.append(s)
        state[anahtar] = baslama.isoformat()

    if yeni_uyarilar:
        satirlar = []
        for s in yeni_uyarilar[:10]:
            satirlar.append(
                f"{s['etiket']} [{s['piyasa']} • {s['vade']}] {s['sembol']} "
                f"({s['fiyat']} {s['para_birimi']}) Skor: {s['skor']}/10 | {s['gerekce']}"
            )
        mesaj = "\n".join(satirlar)
        bildirim_gonder(f"Piyasa Botu: {len(yeni_uyarilar)} yeni sinyal", mesaj)
        print(f"[BİLDİRİM] {len(yeni_uyarilar)} yeni yüksek puanlı sinyal işlendi.")

    # Çok eski cooldown kayıtlarını temizle
    temiz_state = {}
    for k, v in state.items():
        try:
            if datetime.fromisoformat(v) > baslama - timedelta(days=3):
                temiz_state[k] = v
        except Exception:
            pass
    state_kaydet(temiz_state)


if __name__ == "__main__":
    main()
