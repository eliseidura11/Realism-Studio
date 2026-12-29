# Realism-Studio

Aplicație web locală pentru generarea de **fotografii 4K ultra-realiste** și **clipuri video cinematice 4K la 60fps**, construită pe arhitectura și regulile de siguranță din **Google Colab Offload Kit v2**.

## Pornire rapidă

```bash
cd "/Users/elidura/Gravity - Applicatie/realism-studio"
./start.sh
```

Apoi deschide în browser: **http://127.0.0.1:8765**

## Cum conectezi Google Colab GPU din abonamentul tău Gemini (o singură dată)

1. Deschide aplicația și apasă butonul **„Conectează Colab”** din bara de sus (sau rulează `./.venv/bin/colab usage` în terminal).
2. Autentifică-te în browser cu contul Google pe care ai abonamentul **Google AI Pro / Plus / Ultra**.
3. Apasă **„Test GPU 5s”** pentru a verifica alocarea NVIDIA T4/L4 și oprirea automată (`0 GPU active`).

## Protecții integrate (Zero Surprize la Cost)

- **Zero Idle Burn (`try/finally colab stop`)**: fiecare job închide garantat GPU-ul din Google Colab imediat după descărcarea fișierului 4K, chiar și în caz de eroare.
- **Slot-Lock & Config Izolat**: maximum 2 GPU-uri concurente (`colab_slot_lock.py`) și fișiere de sesiune izolate în `/tmp/colab_<job>.json`.
- **Fallback Automat `L4` -> `T4`**: cere întâi `L4` (24 GB VRAM) și comută automat pe `T4` (15 GB VRAM) dacă Google Colab are capacitate ocupată temporar (HTTP 503).
- **Contract Anti-CGI**: adaugă automat optică reală full-frame (Canon EOS R5 85mm / 24mm TS-E, ARRI Alexa 35, Hasselblad X2D), lumină fizică 5400K, micro-textură naturală și restaurare facială **GFPGAN 80/20** (fără piele de plastic).
