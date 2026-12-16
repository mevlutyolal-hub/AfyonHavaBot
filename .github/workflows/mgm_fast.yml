name: Hizli MGM Canli Guncelleme

on:
  schedule:
    - cron: '*/15 * * * *'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  fast-mgm-sync:
    runs-on: ubuntu-latest

    steps:
      - name: Depoyu indir
        uses: actions/checkout@v4

      - name: Python kur
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Bagimliliklari yukle
        run: pip install requests pandas pytz

      - name: MGM Canli Verisini Cek
        env:
          NTFY_TOPIC: ${{ secrets.NTFY_TOPIC }}
        run: python mgm_fast_update.py

      - name: JSON ve Zirve Kaydini Guncelle
        run: |
          git config --local user.email "github-actions[bot]@users.noreply.github.com"
          git config --local user.name "github-actions[bot]"
          git add docs/weather_data.json daily_mgm_peak.json alert_state.json
          git diff --quiet && git diff --staged --quiet || (git commit -m "MGM hizli guncelleme" && git push)