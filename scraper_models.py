import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from bs4 import BeautifulSoup
import pandas as pd
import numpy as np
from datetime import datetime
import pytz

LOCATIONS = {
    "Emirdağ": {
        "lat": 39.0197,
        "lon": 31.1500,
        "elev": 980,
        "meteologix_url": "https://meteologix.com/tr/forecast/315726-emirdag",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118673"
    },
    "Bolvadin": {
        "lat": 38.7111,
        "lon": 31.0486,
        "elev": 1015,
        "meteologix_url": "https://meteologix.com/tr/forecast/320977-bolvadin",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118669"
    },
    "Bayat": {
        "lat": 38.9831,
        "lon": 30.9247,
        "elev": 1060,
        "meteologix_url": "https://meteologix.com/tr/forecast/321772-bayat",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118668"
    },
    "Kemerkaya": {
        "lat": 38.9036,
        "lon": 31.1064,
        "elev": 1150,
        "meteologix_url": "https://meteologix.com/tr/forecast/307512-kemerkaya",
        "wetterzentrale_url": "https://www.wetterzentrale.de/en/show_diagrams.php?model=gfs&var=201&geoid=118669"
    },
    "Avdan (Kemerkaya)": {
        "lat": 38.9265,
        "lon": 31.1245,
        "elev": 1350,
        "meteologix_url": "https://meteologix.com/tr/forecast/307512-kemerkaya",
        "wetterzentrale_url": "

