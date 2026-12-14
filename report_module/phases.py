"""Enterprise match-phase taxonomy and scoring, exposed as report distributions.

Use the Enterprise role definitions and metric scoring rules.
Distributions are computed without model interpretation.
"""
from __future__ import annotations
from report_module.scouting_evidence import sanitize_scouting_documents
from report_module.metric_validation import numeric, percentage, sanitize_percentages, valid_metric
from report_module.rate_evidence import VERSION as RATE_EVIDENCE_VERSION, key as rate_metric_key, rate_value

from hashlib import sha256
import json
import math
from report_module.snapshot_cache import SnapshotCache
from typing import Any, Dict, List, Optional, Tuple
from constants_module.constants import ROLE_LONG_TO_SHORT, ROLE_SHORT_TO_LONG

WIDE_PHASE_ROLES = {"LW", "RW", "LM", "RM"}

FULLBACK_PHASE_ROLES = {"LB", "RB"}

OUTFIELD_PHASES = ["Build-up", "Progression", "Final Third", "High Block", "Mid Block", "Low Block"]

GOALKEEPER_PHASES = ["Build-up", "Low Block"]

SECOND_BALL_COLLECTOR = {
    "name": "Second-Ball Collector",
    "description": "Ön alan baskısının arkasındaki seken topları kazanır.",
    "metrics": ["Ball Recovery", "Aerials Won", "Duels Won", "Touches"],
}
HIGH_BLOCK_PASSING_LANE_BLOCKER = {
    "name": "High-Block Passing-Lane Blocker",
    "description": "Ön alan presinde rakibin merkezden çıkış paslarını kapatır.",
    "metrics": ["Interceptions", "Ball Recovery", "Tackles Won"],
}
WIDE_HIGH_BLOCK_PASSING_LANE_BLOCKER = {
    "name": "Wide Passing-Lane Blocker",
    "description": "Rakibin bek ve kanat arasındaki pas bağlantısını sınırlar.",
    "metrics": ["Interceptions", "Ball Recovery", "Touches", "Tackles Won"],
}
LOW_BLOCK_PASSING_LANE_BLOCKER = {
    "name": "Low-Block Passing-Lane Blocker",
    "description": "Ceza sahası önünde rakibin içeriye oynayabileceği pas kanallarını kapatır.",
    "metrics": ["Interceptions", "Clearances", "Ball Recovery", "Dribbled Past"],
}
LOW_BLOCK_PRESSER = {
    "name": "Low-Block Presser",
    "description": "Alçak blok düzenini koruyarak ceza sahası önünde topu alan rakibe baskı yapar.",
    "metrics": ["Tackles Won", "Dribbled Past", "Tackles", "Fouls", "Clearances"],
}
COUNTER_INITIATOR = {
    "name": "Counter Initiator",
    "description": "Top kazanıldığında ilk yaratıcı pası veya driplingi yapar.",
    "metrics": ["Accurate Passes (%)", "Key Passes", "Through Balls Won", "Successful Dribbles", "Fouls Drawn", "Turn Over"],
}
BUILD_UP_BALL_CARRIER = {
    "name": "Central Ball Carrier",
    "description": "Dripling ile topu birinci bölgeden ikinci bölgeye taşır.",
    "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Dispossessed", "Fouls Drawn", "Possession Lost"],
}
PROGRESSION_BALL_CARRIER = {
    "name": "Central Ball Carrier in Progression",
    "description": "Top sürerek rakip orta saha hattını geçer.",
    "metrics": ["Successful Dribbles", "Dribble Accuracy (%)", "Fouls Drawn", "Dispossessed", "Possession Lost"],
}
COMBINATION_MIDFIELDER = {
    "name": "Combination Midfielder",
    "description": "Yakın takım arkadaşlarıyla kısa pas bağlantıları kurarak topun merkezden ilerlemesine yardım eder.",
    "metrics": ["Passes", "Accurate Passes (%)", "Touches", "Possession Lost"],
}
GOAL_CONTRIBUTOR = {
    "name": "Goal Contributor",
    "description": "Son üçte birde gol ve asistle doğrudan skor katkısı verir.",
    "metrics": ["Goals", "Assists"],
    "combined_metric_max": 0.7,
}
CENTRAL_MID_BLOCK_PRESSER = {
    "name": "Central Mid-Block Presser",
    "description": "Orta blokta merkezde topu alan rakibe baskı yapar.",
    "metrics": ["Tackles", "Tackles Won", "Total Duels", "Duels Won", "Fouls"],
}
BOX_ARRIVING_MIDFIELDER = {
    "name": "Box-Arriving Midfielder",
    "description": "İkinci dalga koşularıyla gol pozisyonuna girer.",
    "metrics": ["Goals", "Goal Conversion (%)", "Fouls Drawn", "Expected Goals", "Shot Quality (%)"],
}
PHASE_ROLE_TAXONOMY: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
    "GK": {
        "Build-up": [
            {
                "name": "Traditional Goalkeeper",
                "description": "Geriden oyun kurulumuna sınırlı katılır ve ayağına gelen toplarda basit pasları tercih eder.",
                "metrics": ["Passes", "Touches"],
                "lower_is_better": True,
            },
            {
                "name": "Long-Distribution Goalkeeper",
                "description": "Rakibin baskısını uzun paslarla aşarak topu doğrudan orta saha veya hücum hattına ulaştırmaya çalışır.",
                "metrics": ["Long Balls", "Long Balls Won (%)", "Long Balls Won", "Turn Over"],
            },
            {
                "name": "Playmaking Goalkeeper",
                "description": "Kısa ve uzun pasları birlikte kullanır; rakibin baskısına göre çıkış yönünü belirler ve takımın oyun kurulumuna aktif olarak katılır.",
                "metrics": ["Touches", "Passes", "Accurate Passes (%)", "Possession Lost", "Error Lead To Shot"],
            },
        ],
        "Low Block": [
            {
                "name": "Shot-Stopping Goalkeeper",
                "description": "Kaleye yakın konumlanır ve özellikle ceza sahası içinden gelen şutları kurtarır.",
                "metrics": ["Saves", "Saves Insidebox", "Goals Conceded", "Error Lead To Goal", "Error Lead To Shot"],
            },
            {
                "name": "Box-Commanding Goalkeeper",
                "description": "Ortalar, duran toplar ve hava toplarında ceza sahasına müdahale eder; hava toplarında fiziksel üstünlük kurarak savunmanın üzerindeki baskıyı azaltır.",
                "metrics": [
                    "Aerials",
                    "Aerials Won",
                    "Aerials Won (%)",
                    "Clearances",
                    "Clearance Offline",
                    "Ball Recovery",
                    "Total Duels",
                    "Duels Won",
                    "Duels Won (%)",
                ],
            },
            {
                "name": "Last-Action Goalkeeper",
                "description": "Savunma hattı geçildiğinde son müdahaleyi yapan oyuncudur; kritik pozisyonlarda topu uzaklaştırır ve doğrudan gole veya şuta yol açabilecek hataları sınırlamaya çalışır.",
                "metrics": [
                    "Last Man Tackle",
                    "Clearances",
                    "Clearance Offline",
                    "Ball Recovery",
                    "Goals Conceded",
                    "Error Lead To Goal",
                    "Error Lead To Shot",
                    "Fouls",
                    "Penalties Committed",
                ],
            },
        ],
    },
    "CF": {
        "Build-up": [
            {"name": "Defense-Pinning Forward", "description": "Rakip stoperleri geriye iterek takımın ilk bölgeden çıkmasına alan sağlar.", "metrics": ["Total Duels", "Fouls Drawn", "Touches", "Shots Total"]},
            {"name": "Depth-Running Forward", "description": "İlk bölgeden atılacak dikey paslar için savunma arkasına koşu tehdidi sunar.", "metrics": ["Touches", "Fouls Drawn", "Possession Lost", "Offsides"]},
            {"name": "Long-Ball Target", "description": "Uzun paslarda hedef olur; hava ve fiziksel mücadelelerle ikinci top fırsatı sağlar.", "metrics": ["Aerials", "Aerials Won", "Aerials Won (%)", "Total Duels", "Duels Won", "Duels Won (%)", "Long Balls Won", "Fouls Drawn", "Possession Lost"]},
        ],
        "Progression": [
            {"name": "Depth-Running Forward", "description": "İkinci bölgede savunma arkasına koşularla dikey pas seçeneği oluşturur.", "metrics": ["Shots Total", "Shots On Target", "Expected Goals", "Dispossessed", "Offsides"]},
            {"name": "Ball-Securing Forward", "description": "Sırtı dönük oyunda topu koruyarak takım arkadaşlarının hücuma katılmasını sağlar.", "metrics": ["Total Duels", "Duels Won", "Duels Won (%)", "Dispossessed", "Possession Lost", "Fouls Drawn", "Accurate Passes (%)"]},
            {"name": "Link Forward", "description": "İkinci bölgede topu kanatlara veya hücum orta sahasına aktararak hücum bağlantısını kurar.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Key Passes", "Assists", "Touches", "Turn Over"]},
        ],
        "Final Third": [
            {"name": "Finishing Forward", "description": "Ceza sahasında şut kalitesi, gol üretimi ve bitiricilik verimliliğiyle öne çıkar.", "metrics": ["Goals", "Expected Goals", "Expected Goals On Target", "Shooting Performance", "Goal Conversion (%)", "On-Target to Goal Conversion (%)", "Shots On Target (%)", "Shot Quality (%)", "Aerials Won", "Aerials Won (%)", "Big Chances Missed"]},
            {"name": "Service Forward", "description": "Sonlandırıcı rolün yanında takım arkadaşlarına pozisyon hazırlayan bağlantı oyuncusu olur.", "metrics": ["Assists", "Key Passes", "Assist Efficiency (%)", "Big Chances Created", "Accurate Passes (%)", "Through Balls", "Through Balls Won", "Aerials Won", "Duels Won", "Fouls Drawn"]},
        ],
        "High Block": [
            {"name": "Front-Line Presser", "description": "Rakip stoper ve kaleciye direkt baskı uygular.", "metrics": ["Tackles", "Tackles Won", "Tackles Won (%)", "Interceptions", "Ball Recovery", "Fouls", "Total Duels"]},
            {"name": "Passing-Lane Blocker", "description": "Rakibin merkez ve stoper bağlantılarını pas açılarını kapatarak sınırlar.", "metrics": ["Interceptions", "Ball Recovery", "Touches"]},
        ],
        "Mid Block": [
            {"name": "Holding-Midfield Blocker", "description": "Rakibin stoper ile ön libero arasındaki pas bağlantısını kapatır.", "metrics": ["Interceptions", "Dribbled Past", "Ball Recovery", "Duels Won"]},
            {"name": "Transition Threat", "description": "Takım topu kazandığında hızlı hücum için ileri pozisyonunu korur.", "metrics": ["Offsides", "Shots Total", "Fouls Drawn", "Touches", "Dispossessed", "Possession Lost"]},
            {"name": "Forward Mid-Block Presser", "description": "Orta blokta öne çıkarak rakibin topla merkezden ilerlemesini zorlaştırır.", "metrics": ["Tackles", "Tackles Won", "Interceptions", "Ball Recovery", "Fouls"]},
        ],
        "Low Block": [
            {"name": "Counter-Outlet Forward", "description": "Takım savunmadan çıktığında ilk hedef oyuncu olur.", "metrics": ["Aerials Won", "Duels Won", "Fouls Drawn", "Accurate Passes (%)", "Possession Lost", "Touches"]},
            {"name": "Set-Piece Defender", "description": "Ceza sahası savunmasında hava toplarına ve uzaklaştırmalara destek verir.", "metrics": ["Aerials", "Aerials Won", "Aerials Won (%)", "Clearances", "Blocked Shots", "Ball Recovery"]},
            {"name": "Hold-Up Outlet Forward", "description": "Top kazanıldığında ilk pası veya uzun topu koruyarak takımın bloktan çıkmasını sağlar.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Total Duels", "Fouls Drawn", "Dispossessed", "Turn Over"]},
        ],
    },
    "WIDE": {
        "Build-up": [
            {"name": "Width-Holding Winger", "description": "Çizgi genişliğini koruyarak ilk bölgeden pasla çıkışa yardım eder.", "metrics": ["Touches", "Total Crosses", "Fouls Drawn", "Passes"]},
            {"name": "Link-Up Winger", "description": "Bek ve merkez oyuncularıyla güvenli pas bağlantıları oluşturur.", "metrics": ["Passes", "Accurate Passes (%)", "Backward Passes", "Possession Lost", "Turn Over"]},
        ],
        "Progression": [
            {"name": "One-v-One Winger", "description": "Rakip oyuncuları dripling ile geçerek savunma dengesini bozar.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Fouls Drawn", "Dispossessed", "Possession Lost"]},
            {"name": "Wide Line-Breaking Passer", "description": "İleri paslarla rakip orta saha hattını aşarak topu son üçte bire taşır.", "metrics": ["Passes In Final Third", "Accurate Passes (%)", "Through Balls Won"]},
            {"name": "Combination Winger", "description": "Bek, orta saha ve hücum oyuncularıyla kısa pas bağlantıları kurar.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Key Passes", "Through Balls", "Through Balls Won", "Assists"]},
        ],
        "Final Third": [
            {"name": "Touchline Creator", "description": "Kanattan orta ve servis üretimine odaklanır.", "metrics": ["Total Crosses", "Accurate Crosses", "Successful Crosses (%)", "Assists", "Big Chances Created", "Assist Efficiency (%)"]},
            {"name": "Inside Forward", "description": "İçe kat ederek şut ve gol tehdidi oluşturur.", "metrics": ["Shots Total", "Shots On Target", "Shots On Target (%)", "Expected Goals", "Shooting Performance", "Goal Conversion (%)", "Goals"]},
            {"name": "Creative Winger", "description": "Son pas, kilit pas ve büyük şans yaratımıyla öne çıkar.", "metrics": ["Key Passes", "Assists", "Assist Efficiency (%)", "Big Chances Created", "Through Balls", "Through Balls Won", "Passes In Final Third"]},
        ],
        "High Block": [
            {"name": "Full-Back Presser", "description": "Rakip beke doğrudan baskı uygular.", "metrics": ["Tackles", "Tackles Won", "Tackles Won (%)", "Interceptions", "Ball Recovery", "Fouls"]},
            WIDE_HIGH_BLOCK_PASSING_LANE_BLOCKER,
            SECOND_BALL_COLLECTOR,
        ],
        "Mid Block": [
            {"name": "Wide Mid-Block Presser", "description": "Orta blokta kanatta topu alan rakibe baskı yapar.", "metrics": ["Tackles", "Tackles Won", "Total Duels", "Duels Won", "Fouls"]},
            {"name": "Wide Mid-Block Passing-Lane Blocker", "description": "Orta blokta rakibin kanada ve kanattan merkeze oynadığı pas yollarını kapatır.", "metrics": ["Interceptions", "Ball Recovery"]},
            {"name": "Transition Winger", "description": "Top kazanıldığında hızlı şekilde hücuma çıkar.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Passes In Final Third", "Key Passes", "Fouls Drawn", "Possession Lost"]},
        ],
        "Low Block": [
            {"name": "Full-Back Supporter", "description": "Kendi bekine ikili savunmada destek verir.", "metrics": ["Tackles", "Tackles Won", "Interceptions", "Total Duels", "Duels Won", "Dribbled Past"]},
            {"name": "Box Support Winger", "description": "Ceza sahasına geri dönerek ortaların, şutların ve ikinci topların savunulmasına destek verir.", "metrics": ["Aerials Won", "Aerials Won (%)", "Clearances", "Blocked Shots", "Ball Recovery"]},
            {"name": "Counter Carrier", "description": "Top kazanıldığında dripling veya ileri pasla kontrayı başlatır.", "metrics": ["Successful Dribbles", "Dribble Accuracy (%)", "Accurate Passes (%)", "Passes In Final Third", "Fouls Drawn", "Dispossessed"]},
        ],
    },
    "CAM": {
        "Build-up": [
            {"name": "Between-Lines Connector", "description": "Savunma ve orta saha hatları arasında pas bağlantısı oluşturur.", "metrics": ["Touches", "Passes", "Accurate Passes", "Accurate Passes (%)", "Backward Passes", "Turn Over", "Possession Lost"]},
            {"name": "Drifting Playmaker", "description": "Kanada açılarak genişlik sağlar ve ilk baskı hattından çıkışa yardım eder.", "metrics": ["Long Balls Won", "Aerials", "Aerials Won", "Aerials Won (%)", "Passes", "Accurate Passes", "Accurate Passes (%)", "Touches", "Fouls Drawn"]},
        ],
        "Progression": [
            {"name": "Between-Lines Playmaker", "description": "Rakip orta saha ve savunma hattı arasında top alır.", "metrics": ["Touches", "Passes In Final Third", "Key Passes", "Fouls Drawn", "Dispossessed", "Accurate Passes (%)"]},
            {"name": "Depth Runner", "description": "Rakip orta saha hattının arkasına topsuz koşuyla pas seçeneği oluşturur; katkısı doğrudan koşu verisi yerine hücum sinyalleriyle tahmin edilir.", "metrics": ["Expected Goals", "Fouls Drawn", "Shots On Target"]},
            {"name": "Central Dribbler", "description": "Top sürerek rakip orta saha hattını aşar.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Fouls Drawn", "Dispossessed", "Possession Lost"]},
        ],
        "Final Third": [
            {"name": "Final-Pass Creator", "description": "Kilit pas ve asist üretimiyle hücumu tamamlar.", "metrics": ["Assists", "Key Passes", "Big Chances Created", "Assist Efficiency (%)", "Through Balls Won", "Passes In Final Third"]},
            {**BOX_ARRIVING_MIDFIELDER, "name": "Second Forward"},
            {"name": "Shooting Threat", "description": "Ceza sahası çevresinden düzenli şut üretir.", "metrics": ["Shots Total", "Shots On Target (%)", "Shooting Performance"]},
        ],
        "High Block": [
            {"name": "Pivot-and-Center-Back Presser", "description": "Rakip ön libero veya stoperlere baskı yaparak merkezden oyun kurmayı bozar.", "metrics": ["Interceptions", "Tackles", "Tackles Won", "Ball Recovery", "Fouls", "Total Duels"]},
            SECOND_BALL_COLLECTOR,
            HIGH_BLOCK_PASSING_LANE_BLOCKER,
        ],
        "Mid Block": [
            {"name": "Central Passing-Lane Blocker", "description": "Rakibin merkezden hat kıran paslarını sınırlar.", "metrics": ["Interceptions", "Ball Recovery", "Touches", "Total Duels", "Duels Won"]},
            {"name": "Press Trigger", "description": "Hatalı pas veya geri paslarda baskıyı başlatır.", "metrics": ["Tackles", "Tackles Won", "Interceptions", "Ball Recovery", "Fouls"]},
            {"name": "Transition Playmaker", "description": "Top kazanıldığında hücumcuları hızlı şekilde oyuna sokar.", "metrics": ["Key Passes", "Through Balls", "Through Balls Won", "Passes In Final Third", "Assists"]},
        ],
        "Low Block": [
            LOW_BLOCK_PASSING_LANE_BLOCKER,
            LOW_BLOCK_PRESSER,
            COUNTER_INITIATOR,
        ],
    },
    "CM": {
        "Build-up": [
            {"name": "First-Pass Player", "description": "Stoperlerden top alarak takımın oyun kurulumunu başlatır.", "metrics": ["Touches", "Passes", "Accurate Passes", "Accurate Passes (%)", "Backward Passes", "Possession Lost"]},
            {"name": "Press-Breaking Passer", "description": "Baskı hattının arkasına pas atarak oyunu ilerletir.", "metrics": ["Accurate Passes", "Accurate Passes (%)", "Long Balls", "Long Balls Won", "Through Balls Won", "Turn Over"]},
            BUILD_UP_BALL_CARRIER,
        ],
        "Progression": [
            {"name": "Vertical Passer", "description": "Merkezden final bölgesine hat kıran paslar verir.", "metrics": ["Passes In Final Third", "Key Passes", "Through Balls", "Through Balls Won", "Accurate Passes (%)"]},
            COMBINATION_MIDFIELDER,
            PROGRESSION_BALL_CARRIER,
        ],
        "Final Third": [
            {"name": "Front-Line Connector", "description": "Ceza sahası çevresinde pas dolaşımını sürdürür.", "metrics": ["Passes In Final Third", "Accurate Passes", "Accurate Passes (%)", "Key Passes", "Touches"]},
            BOX_ARRIVING_MIDFIELDER,
            GOAL_CONTRIBUTOR,
        ],
        "High Block": [
            {"name": "Central Front-Line Presser", "description": "Öne çıkarak rakibin oyun kuran oyuncularına baskı yapar.", "metrics": ["Tackles", "Tackles Won", "Interceptions", "Ball Recovery", "Total Duels", "Fouls"]},
            {"name": "Second-Ball Winner", "description": "Pres sonrası seken topları kazanır.", "metrics": ["Ball Recovery", "Duels Won", "Aerials Won", "Interceptions", "Touches"]},
            HIGH_BLOCK_PASSING_LANE_BLOCKER,
        ],
        "Mid Block": [
            CENTRAL_MID_BLOCK_PRESSER,
            {"name": "Passing-Lane Blocker", "description": "Rakibin merkez ve hatlar arasındaki pas bağlantılarını kapatarak oyunun yönünü belirler. Doğrudan topa gitmekten çok doğru pozisyon alarak rakibin ilerlemesini zorlaştırır.", "metrics": ["Interceptions", "Ball Recovery", "Touches", "Tackles", "Accurate Passes (%)"]},
            {"name": "Transition Connector", "description": "Orta blokta kazanılan topu ileri pasla veya taşıyarak hücuma bağlar.", "metrics": ["Passes In Final Third", "Through Balls Won", "Successful Dribbles", "Key Passes"]},
        ],
        "Low Block": [
            LOW_BLOCK_PRESSER,
            LOW_BLOCK_PASSING_LANE_BLOCKER,
            COUNTER_INITIATOR,
        ],
    },
    "CDM": {
        "Build-up": [
            {"name": "Defensive Link Player", "description": "Stoperlerle orta saha arasında pas istasyonu olur.", "metrics": ["Touches", "Backward Passes", "Accurate Passes (%)", "Possession Lost"]},
            {"name": "First-Pass Specialist", "description": "Baskı altında oyunu güvenli ve doğru paslarla başlatır.", "metrics": ["Accurate Passes (%)", "Long Balls", "Long Balls Won", "Long Balls Won (%)", "Turn Over", "Error Lead To Shot"]},
            BUILD_UP_BALL_CARRIER,
        ],
        "Progression": [
            {"name": "Vertical Playmaker", "description": "Merkezden hücum hattına dikey paslar verir.", "metrics": ["Passes In Final Third", "Through Balls", "Through Balls Won", "Accurate Passes (%)", "Key Passes"]},
            PROGRESSION_BALL_CARRIER,
            COMBINATION_MIDFIELDER,
        ],
        "Final Third": [
            {"name": "Rest-Defense Player", "description": "Takım hücum ederken kontra hücumlara karşı pozisyon alır.", "metrics": ["Interceptions", "Ball Recovery", "Tackles", "Tackles Won", "Fouls"]},
            GOAL_CONTRIBUTOR,
            {"name": "Attack Redirector", "description": "Geri dönen toplarla hücum yönünü yeniden kurar.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Long Balls Won", "Passes In Final Third"]},
        ],
        "High Block": [
            {"name": "Central Presser", "description": "Rakip orta saha oyuncusuna baskı uygular.", "metrics": ["Tackles", "Tackles Won", "Interceptions", "Total Duels", "Fouls"]},
            HIGH_BLOCK_PASSING_LANE_BLOCKER,
            {"name": "Press-Cover Player", "description": "Ön alan baskısının arkasındaki boşluğu korur.", "metrics": ["Ball Recovery", "Interceptions", "Aerials Won", "Duels Won", "Touches"]},
        ],
        "Mid Block": [
            CENTRAL_MID_BLOCK_PRESSER,
            {"name": "Passing-Lane Blocker", "description": "Rakibin merkez ve hatlar arasındaki pas bağlantılarını kapatarak oyunun yönünü belirler. Doğrudan topa gitmekten çok doğru pozisyon alarak rakibin ilerlemesini zorlaştırır.", "metrics": ["Interceptions", "Ball Recovery", "Touches", "Tackles", "Accurate Passes (%)"]},
            {"name": "Mid-Block Second-Ball Collector", "description": "Orta blokta müdahale ya da hava mücadelesinden seken topları kazanır.", "metrics": ["Ball Recovery", "Aerials Won", "Duels Won", "Clearances"]},
        ],
        "Low Block": [
            LOW_BLOCK_PRESSER,
            LOW_BLOCK_PASSING_LANE_BLOCKER,
            COUNTER_INITIATOR,
        ],
    },
    "FB": {
        "Build-up": [
            {"name": "Safe-Passing Full-Back", "description": "Baskı altında düşük riskli ve doğru paslarla oyun kurulumunu sürdürür.", "metrics": ["Accurate Passes (%)", "Possession Lost", "Turn Over", "Dispossessed", "Error Lead To Shot", "Error Lead To Goal"]},
            {"name": "Ball-Carrying Full-Back", "description": "Dripling yoluyla ilk baskı hattını aşar.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Fouls Drawn", "Dispossessed"]},
            {"name": "Wide Outlet Full-Back", "description": "Kanatta geniş pas seçeneği oluşturarak ilk bölgeden çıkışı sağlar.", "metrics": ["Touches", "Passes", "Accurate Passes", "Accurate Passes (%)", "Backward Passes"]},
        ],
        "Progression": [
            {"name": "Overlapping Full-Back", "description": "Kanat oyuncusunun dışından ileri koşular yapar.", "metrics": ["Touches", "Total Crosses", "Passes In Final Third", "Successful Dribbles", "Fouls Drawn"]},
            {"name": "Combination Full-Back", "description": "Kanat ve merkez oyuncularıyla pas bağlantıları kurar.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Key Passes", "Through Balls Won"]},
            {"name": "Progression Ball-Carrying Full-Back", "description": "Top sürerek rakip orta saha hattını aşar ve hücumu ileri taşır.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Fouls Drawn", "Dispossessed", "Possession Lost"]},
        ],
        "Final Third": [
            {"name": "Crossing Full-Back", "description": "Kanattan ceza sahasına servis üretir.", "metrics": ["Total Crosses", "Accurate Crosses", "Successful Crosses (%)", "Assists", "Big Chances Created"]},
            {"name": "Inverted-Channel Full-Back", "description": "Yarı koridora girerek pas bağlantısı kurar ve merkezde sayısal üstünlük oluşturur.", "metrics": ["Passes In Final Third", "Passes", "Accurate Passes", "Accurate Passes (%)", "Key Passes", "Through Balls", "Through Balls Won", "Touches", "Possession Lost"]},
            {"name": "Counter-Preventing Full-Back", "description": "Takım hücum ederken topun gerisinde konumlanıp olası top kaybı sonrası rakibin kontra çıkışını sınırlar.", "metrics": ["Interceptions", "Ball Recovery", "Tackles", "Tackles Won", "Fouls"]},
        ],
        "High Block": [
            {"name": "High-Pressing Full-Back", "description": "Rakip kanat veya bek oyuncusuna önden baskı yapar.", "metrics": ["Tackles", "Tackles Won", "Tackles Won (%)", "Interceptions", "Ball Recovery"]},
            WIDE_HIGH_BLOCK_PASSING_LANE_BLOCKER,
            {"name": "High-Line Defender", "description": "Savunma arkasına atılan topları karşılar.", "metrics": ["Interceptions", "Ball Recovery", "Clearances", "Aerials Won", "Dribbled Past"]},
        ],
        "Mid Block": [
            {"name": "Full-Back Mid-Block Presser", "description": "Orta blokta kanatta topu alan rakibe baskı yapar.", "metrics": ["Tackles", "Tackles Won", "Total Duels", "Duels Won", "Fouls"]},
            {"name": "Passing-Lane Blocker", "description": "Bek, kanat ve merkez arasındaki pas bağlantılarını kapatır.", "metrics": ["Interceptions", "Ball Recovery", "Touches", "Tackles", "Clearances", "Dribbled Past"]},
            {"name": "Transition Full-Back", "description": "Orta blokta kazanılan topu kanattan ileri pasla veya taşıyarak hücuma bağlar.", "metrics": ["Passes In Final Third", "Through Balls Won", "Successful Dribbles", "Key Passes"]},
        ],
        "Low Block": [
            LOW_BLOCK_PRESSER,
            LOW_BLOCK_PASSING_LANE_BLOCKER,
            COUNTER_INITIATOR,
        ],
    },
    "CB": {
        "Build-up": [
            {"name": "Safe Playmaking Center-Back", "description": "Savunmadan doğru ve güvenli paslarla oyunu başlatır.", "metrics": ["Passes", "Accurate Passes", "Accurate Passes (%)", "Touches", "Possession Lost", "Error Lead To Goal"]},
            {"name": "Ball-Carrying Center-Back", "description": "Rakip baskı yapmadığında dripling ile alan kazanır.", "metrics": ["Dribble Attempts", "Successful Dribbles", "Dribble Accuracy (%)", "Dispossessed", "Turn Over"]},
        ],
        "Progression": [
            {"name": "Vertical-Passing Center-Back", "description": "Topu doğrudan orta saha veya hücum hattına aktarır.", "metrics": ["Passes In Final Third", "Key Passes", "Through Balls Won", "Accurate Passes (%)"]},
            {"name": "Distributing Center-Back", "description": "Savunmadan pas dağıtımını yönetir ve uzun pasla oyunun yönünü değiştirir.", "metrics": ["Passes", "Accurate Passes (%)", "Touches", "Long Balls Won", "Possession Lost"]},
            {"name": "Defensive-Balance Center-Back", "description": "Takım ilerlerken geride alan ve geçiş güvenliği sağlar.", "metrics": ["Interceptions", "Ball Recovery", "Tackles", "Total Duels", "Duels Won"]},
        ],
        "Final Third": [
            {"name": "Set-Piece Threat", "description": "Korner ve serbest vuruşlarda hava topu tehdidi oluşturur.", "metrics": ["Aerials", "Aerials Won", "Aerials Won (%)", "Shots Total", "Goals"]},
            {"name": "Final-Third Switcher", "description": "Geri gelen topu karşı kanada aktararak son üçte birde hücumun yönünü değiştirir.", "metrics": ["Long Balls Won (%)", "Long Balls", "Passes In Final Third", "Key Passes"]},
            {"name": "Counter Stopper", "description": "Top kaybında rakibin hızlı hücumunu erken keser.", "metrics": ["Interceptions", "Tackles", "Last Man Tackle", "Ball Recovery", "Fouls", "Yellow Cards"]},
        ],
        "High Block": [
            {"name": "High-Line Center-Back", "description": "Savunma çizgisini önde tutarak takım boyunu kısaltır.", "metrics": ["Interceptions", "Offsides Provoked", "Clearances", "Ball Recovery", "Touches"]},
            {"name": "Long-Ball Defender", "description": "Rakibin baskıdan çıkmak için kullandığı uzun topları karşılar.", "metrics": ["Aerials", "Aerials Won", "Aerials Won (%)", "Clearances", "Duels Won"]},
            {"name": "Depth Defender", "description": "Savunma arkasındaki koşuları ve boş alanı kontrol eder.", "metrics": ["Interceptions", "Last Man Tackle", "Clearances", "Ball Recovery", "Fouls", "Error Lead To Goal"]},
        ],
        "Mid Block": [
            {"name": "Forward Marker", "description": "Rakip santraforla fiziksel mücadele ederek top almasını engeller.", "metrics": ["Total Duels", "Duels Won", "Duels Won (%)", "Aerials Won", "Fouls", "Fouls Drawn"]},
            {"name": "Through-Ball Defender", "description": "Savunma arkasına atılan pasları keser.", "metrics": ["Interceptions", "Ball Recovery", "Clearances", "Last Man Tackle", "Error Lead To Shot"]},
            {"name": "Defensive Organizer", "description": "Pozisyonunu koruyarak savunma hattının dengesini sağlar.", "metrics": ["Interceptions", "Clearances", "Blocked Shots", "Goals Conceded", "Error Lead To Goal", "Rating"]},
        ],
        "Low Block": [
            {"name": "Box Defender", "description": "Ceza sahası içinde şut, pas ve fiziksel mücadelelere müdahale eder.", "metrics": ["Clearances", "Blocked Shots", "Aerials Won", "Interceptions", "Clearance Offline"]},
            {"name": "Full-Back Covering Center-Back", "description": "Bek dışarı çıktığında bek ile stoper arasındaki boşluğu kapatır.", "metrics": ["Tackles", "Tackles Won", "Dribbled Past", "Total Duels", "Interceptions"]},
            COUNTER_INITIATOR,
        ],
    },
}

NEGATIVE_METRIC_RANGES: Dict[str, Tuple[float, float]] = {
    "Goals Conceded": (0, 2),
    "Penalties Committed": (0, 0.15),
    "Penalties Missed": (0, 0.15),
    "Shots Off Target": (0, 2.5),
    "Big Chances Missed": (0, 1),
    "Aerials Lost": (0, 4),
    "Duels Lost": (0, 6),
    "Fouls": (0, 2),
    "Dispossessed": (0, 5),
    "Dribbled Past": (0, 2),
    "Turn Over": (0, 3),
    "Possession Lost": (0, 20),
    "Offsides": (0, 0.3),
    "Own Goals": (0, 0.2),
    "Error Lead To Goal": (0, 0.25),
    "Error Lead To Shot": (0, 0.4),
    "Yellow Cards": (0, 0.4),
    "Yellow & Red Cards": (0, 1),
    "Red Cards": (0, 0.2),
}

PHASE_METRIC_RANGES: Dict[str, Tuple[float, float]] = {
    "Blocked Shots": (0, 0.5),
    "Tackles Won": (0, 1.5),
    "Big Chances Missed": (0, 1),
    "Goals Conceded": (0, 2),
    "Long Balls Won": (0, 2),
    "Successful Crosses (%)": (0, 100),
    "Last Man Tackle": (0, 0.3),
    "Accurate Passes (%)": (0, 100),
    "Aerials Won (%)": (0, 100),
    "Fouls": (0, 2),
    "Hit Woodwork": (0, 0.15),
    "Total Duels": (0, 9),
    "Accurate Passes": (0, 50),
    "Error Lead To Goal": (0, 0.25),
    "Error Lead To Shot": (0, 0.4),
    "Key Passes": (0, 2),
    "Penalties Missed": (0, 0.15),
    "Yellow Cards": (0, 0.4),
    "Duels Won": (0, 6.5),
    "Rating": (0, 10),
    "Shots Total": (0, 2.5),
    "Shots On Target (%)": (0, 100),
    "Expected Goals": (0, 0.6),
    "Expected Goals On Target": (0, 0.4),
    "Shooting Performance": (-0.4, 0.4),
    "Shot Quality (%)": (0, 40),
    "On-Target Shot Quality (%)": (0, 100),
    "Goal Conversion (%)": (0, 40),
    "On-Target to Goal Conversion (%)": (0, 40),
    "Assist Efficiency (%)": (0, 25),
    "Dribble Accuracy (%)": (0, 75),
    "Total Crosses": (0, 3),
    "Passes": (0, 50),
    "Offsides": (0, 0.3),
    "Aerials Lost": (0, 4),
    "Penalties Committed": (0, 0.15),
    "Possession Lost": (0, 20),
    "Long Balls": (0, 4),
    "Aerials Won": (0, 4),
    "Clearances": (0, 1),
    "Man Of Match": (0, 0.15),
    "Match Count": (0, 35),
    "Ball Recovery": (0, 3),
    "Red Cards": (0, 0.2),
    "Accurate Crosses": (0, 1.5),
    "Goals": (0, 0.4),
    "Offsides Provoked": (0, 0.5),
    "Aerials": (0, 5),
    "Saves": (0, 4),
    "Touches": (0, 50),
    "Assists": (0, 0.3),
    "Minutes Played": (0, 90),
    "Dribble Attempts": (0, 2),
    "Tackles": (0, 3),
    "Turn Over": (0, 3),
    "Fouls Drawn": (0, 2),
    "Big Chances Created": (0, 0.75),
    "Long Balls Won (%)": (0, 100),
    "Penalties Scored": (0, 0.15),
    "Penalties Won": (0, 0.1),
    "Duels Lost": (0, 6),
    "Penalties Saved": (0, 0.5),
    "Saves Insidebox": (0, 4),
    "Shots Off Target": (0, 2.5),
    "Good High Claim": (0, 1.5),
    "Dispossessed": (0, 5),
    "Shots On Target": (0, 1.25),
    "Through Balls Won": (0, 0.25),
    "Duels Won (%)": (0, 100),
    "Punches": (0, 0.75),
    "Successful Dribbles": (0, 2),
    "Tackles Won (%)": (0, 100),
    "Interceptions": (0, 2),
    "Yellow & Red Cards": (0, 1),
    "Backward Passes": (0, 10),
    "Captain": (0, 0.5),
    "Own Goals": (0, 0.2),
    "Dribbled Past": (0, 2),
    "Clearance Offline": (0, 0.05),
    "Through Balls": (0, 0.5),
    "Passes In Final Third": (0, 6),
}

def _role_short(value: Any) -> Optional[str]:
    if value is None:
        return None
    raw = str(value).strip()
    if not raw:
        return None
    upper = raw.upper()
    if upper in ROLE_SHORT_TO_LONG:
        return upper
    return ROLE_LONG_TO_SHORT.get(raw.lower())

def _normalized_position_counts(value: Any) -> Dict[str, int]:
    if not isinstance(value, dict):
        return {}
    counts: Dict[str, int] = {}
    for raw_role, raw_count in value.items():
        short = _role_short(raw_role)
        if not short:
            continue
        try:
            count = int(float(raw_count))
        except (TypeError, ValueError):
            continue
        if count > 0:
            counts[short] = counts.get(short, 0) + count
    return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

def _is_goalkeeper_card(player_card: Dict[str, Any]) -> bool:
    counts = _normalized_position_counts(
        (player_card or {}).get("position_counts") or (player_card or {}).get("positionCounts")
    )
    raw_roles: List[Any] = list(counts.keys())
    roles_value = (player_card or {}).get("roles")
    if isinstance(roles_value, list):
        raw_roles.extend(roles_value)
    raw_roles.extend(
        [
            (player_card or {}).get("primary_position_code"),
            (player_card or {}).get("role"),
            (player_card or {}).get("position_name"),
            (player_card or {}).get("position"),
        ]
    )
    return any(_role_short(role) == "GK" for role in raw_roles)

def _top_position_roles(player_card: Dict[str, Any], limit: int = 2) -> List[str]:
    counts = _normalized_position_counts(
        (player_card or {}).get("position_counts") or (player_card or {}).get("positionCounts")
    )
    if counts:
        return list(counts.keys())[:limit]

    raw_roles: List[Any] = []
    raw_roles.extend(
        [
            (player_card or {}).get("primary_position_code"),
            (player_card or {}).get("primaryPositionCode"),
            (player_card or {}).get("position_name"),
            (player_card or {}).get("position"),
            (player_card or {}).get("role"),
        ]
    )
    roles_value = (player_card or {}).get("roles")
    if isinstance(roles_value, list):
        raw_roles.extend(roles_value)
    mapped: List[str] = []
    for role in raw_roles:
        short = _role_short(role)
        if short and short not in mapped:
            mapped.append(short)
        if len(mapped) >= limit:
            break
    return mapped

def _required_phase_names(player_card: Dict[str, Any]) -> List[str]:
    if _is_goalkeeper_card(player_card or {}):
        return GOALKEEPER_PHASES
    return OUTFIELD_PHASES

def _taxonomy_key_for_role(role: str) -> Optional[str]:
    if role == "GK":
        return "GK"
    if role in WIDE_PHASE_ROLES:
        return "WIDE"
    if role in FULLBACK_PHASE_ROLES:
        return "FB"
    if role in {"CF", "CAM", "CM", "CDM", "CB"}:
        return role
    return None

def _phase_taxonomy_roles(player_card: Dict[str, Any]) -> List[Tuple[str, float]]:
    counts = _normalized_position_counts(
        (player_card or {}).get("position_counts") or (player_card or {}).get("positionCounts")
    )
    if counts:
        ordered = list(counts.items())[:2]
        total_all = sum(counts.values()) or 0
        if len(ordered) == 1 or total_all <= 0:
            return [(ordered[0][0], 100.0)] if ordered else []
        first_role, first_count = ordered[0]
        second_role, second_count = ordered[1]
        first_pct = (first_count / total_all) * 100
        second_pct = (second_count / total_all) * 100
        selected = [(first_role, first_count)]
        if first_pct - second_pct <= 20:
            selected.append((second_role, second_count))
        selected_total = sum(count for _, count in selected) or 1
        return [(role, (count / selected_total) * 100) for role, count in selected]

    roles = _top_position_roles(player_card or {}, 2)
    return [(roles[0], 100.0)] if roles else []

PHASE_MINIMUM_SUPPORT_COVERAGE = 0.6
PHASE_DISTRIBUTION_EXPONENT = 1.5
PHASE_DISTRIBUTION_MIN_SIGNALS = 2
PHASE_PRIMARY_METRICS = {
    "Traditional Goalkeeper": ("Passes", "Touches"),
    "Long-Distribution Goalkeeper": ("Long Balls", "Long Balls Won (%)"),
    "Playmaking Goalkeeper": ("Passes", "Accurate Passes (%)", "Touches"),
    "Defense-Pinning Forward": ("Total Duels", "Fouls Drawn"),
    "Depth-Running Forward": ("Touches", "Fouls Drawn", "Shots On Target"),
    "Safe-Passing Full-Back": ("Accurate Passes (%)", "Possession Lost"),
    "Safe Playmaking Center-Back": ("Passes", "Accurate Passes (%)"),
    "First-Pass Player": ("Passes", "Accurate Passes (%)"),
    "First-Pass Specialist": ("Accurate Passes (%)", "Turn Over"),
    "Defensive Link Player": ("Touches", "Backward Passes"),
    "Between-Lines Connector": ("Passes", "Accurate Passes (%)", "Touches"),
    "Width-Holding Winger": ("Touches", "Total Crosses"),
    "Link-Up Winger": ("Passes", "Accurate Passes (%)"),
    "Combination Winger": ("Passes", "Accurate Passes (%)"),
    "Combination Midfielder": ("Passes", "Accurate Passes (%)"),
    "Combination Full-Back": ("Passes", "Accurate Passes (%)"),
    "Distributing Center-Back": ("Passes", "Accurate Passes (%)", "Touches"),
    "Final-Third Switcher": ("Long Balls Won (%)", "Long Balls"),
    "Wide Line-Breaking Passer": ("Passes In Final Third", "Accurate Passes (%)"),
    "Vertical Passer": ("Passes In Final Third", "Accurate Passes (%)"),
    "Vertical Playmaker": ("Passes In Final Third", "Accurate Passes (%)"),
    "Vertical-Passing Center-Back": ("Passes In Final Third", "Key Passes"),
    "Passing-Lane Blocker": ("Interceptions", "Ball Recovery"),
    "Central Passing-Lane Blocker": ("Interceptions", "Ball Recovery"),
    "High-Block Passing-Lane Blocker": ("Interceptions", "Ball Recovery"),
    "Wide Passing-Lane Blocker": ("Interceptions", "Ball Recovery"),
    "Wide Mid-Block Passing-Lane Blocker": ("Interceptions", "Ball Recovery"),
    "Low-Block Passing-Lane Blocker": ("Interceptions", "Clearances"),
    "Holding-Midfield Blocker": ("Interceptions", "Dribbled Past"),
    "Front-Line Presser": ("Tackles Won", "Total Duels"),
    "Central Front-Line Presser": ("Tackles Won", "Total Duels"),
    "Full-Back Presser": ("Tackles", "Tackles Won"),
    "High-Pressing Full-Back": ("Tackles", "Tackles Won"),
    "Pivot-and-Center-Back Presser": ("Tackles Won", "Total Duels"),
    "Central Presser": ("Tackles Won", "Total Duels"),
    "Press Trigger": ("Tackles Won", "Fouls"),
    "Forward Mid-Block Presser": ("Tackles Won", "Ball Recovery"),
    "Central Mid-Block Presser": ("Tackles", "Tackles Won", "Duels Won"),
    "Wide Mid-Block Presser": ("Tackles", "Tackles Won", "Duels Won"),
    "Full-Back Mid-Block Presser": ("Tackles", "Tackles Won", "Duels Won"),
    "Low-Block Presser": ("Tackles Won", "Dribbled Past"),
    "Second-Ball Collector": ("Ball Recovery", "Aerials Won"),
    "Mid-Block Second-Ball Collector": ("Ball Recovery", "Duels Won"),
    "High-Line Center-Back": ("Interceptions", "Ball Recovery"),
    "Depth Defender": ("Last Man Tackle", "Clearances"),
    "Through-Ball Defender": ("Interceptions", "Ball Recovery"),
    "Box Defender": ("Clearances", "Blocked Shots"),
    "Full-Back Covering Center-Back": ("Tackles Won", "Dribbled Past"),
    "Depth Runner": ("Shots On Target", "Fouls Drawn"),
    "Second Forward": ("Goals", "Shot Quality (%)"),
    "Box-Arriving Midfielder": ("Goals", "Shot Quality (%)"),
    "Shooting Threat": ("Shots Total", "Shots On Target (%)"),
    "Shot-Stopping Goalkeeper": ("Saves", "Saves Insidebox"),
}
# These inputs are useful only with verified coverage; other signals follow the report's existing rules.
PHASE_COVERAGE_SENSITIVE_METRICS = {
    "Through Balls": None,
    "Through Balls Won": None,
    "Expected Goals": None,
    "Expected Goals On Target": None,
    "Shot Quality (%)": 5,
    "On-Target Shot Quality (%)": 5,
}


def _phase_support_coverage(metadata: Dict[str, Any]) -> Dict[str, Optional[float]]:
    evidence = metadata.get("_rate_inputs")
    matches = numeric(metadata.get("match_count", metadata.get("Match Count")))
    if (not matches or matches <= 0 or not isinstance(evidence, dict)
            or evidence.get("version") != RATE_EVIDENCE_VERSION):
        return {}

    accepted = {}
    for metric, minimum_attempts in PHASE_COVERAGE_SENSITIVE_METRICS.items():
        key = rate_metric_key(metric)
        pooled_value = None
        if minimum_attempts is not None:
            rate = evidence.get("rates", {}).get(key) or {}
            pooled_value = rate_value(key, rate)
            if pooled_value is None or (numeric(rate.get("denominator")) or 0) < minimum_attempts:
                continue
            covered = numeric(rate.get("coverage")) or 0
        else:
            count = evidence.get("counts", {}).get(key) or {}
            covered = numeric(count.get("covered")) or 0
            if metric in {"Through Balls", "Through Balls Won"}:
                value = numeric(metadata.get(key, _metric_value_from_metadata(metadata, metric)))
                total = numeric(count.get("sum"))
                if value is not None and total is not None and value > 0 and math.isclose(
                    value * matches, total, abs_tol=0.00005 * matches
                ):
                    covered = matches
        if covered / matches >= PHASE_MINIMUM_SUPPORT_COVERAGE:
            accepted[metric] = pooled_value
    return accepted


def _metric_context_value(
    metric_docs: List[Dict[str, Any]], metric_name: str, *, nonzero: bool = True
) -> Optional[Any]:
    selected: Optional[Any] = _derived_metric_value(metric_name, metric_docs)
    if selected not in (None, "") and valid_metric(metric_name, selected, nonzero=nonzero):
        return selected
    for doc in metric_docs or []:
        selected = _metric_value_from_metadata(doc.get("metadata") or {}, metric_name)
        if selected not in (None, "") and valid_metric(metric_name, selected, nonzero=nonzero):
            return selected
    return None

def _phase_metric_value(
    metric_docs: List[Dict[str, Any]], metric_name: str, *, nonzero: bool = True
) -> Optional[Any]:
    if metric_name in PHASE_COVERAGE_SENSITIVE_METRICS:
        for doc in metric_docs:
            covered = (doc.get("metadata") or {}).get("_phase_covered_support")
            if covered is None:
                # Archived snapshots do not have source coverage attached.
                return _metric_context_value(metric_docs, metric_name, nonzero=nonzero)
            if metric_name not in covered:
                continue
            value = covered[metric_name]
            if value is None:
                value = _metric_context_value([doc], metric_name, nonzero=nonzero)
            if valid_metric(metric_name, value, nonzero=nonzero):
                return value
        return None
    return _metric_context_value(metric_docs, metric_name, nonzero=nonzero)


def _clamp(value: float, minimum: float = 0.0, maximum: float = 1.0) -> float:
    return max(minimum, min(maximum, value))

def _metric_signal_strength(
    metric_docs: List[Dict[str, Any]], metric_name: str, *, lower_is_better: bool = False
) -> Optional[float]:
    value = _to_float(_phase_metric_value(metric_docs, metric_name, nonzero=not lower_is_better))
    metric_range = PHASE_METRIC_RANGES.get(metric_name) or NEGATIVE_METRIC_RANGES.get(metric_name)
    if value is None or not metric_range:
        return None

    minimum, maximum = metric_range
    if maximum <= minimum:
        return None
    normalized = _clamp((value - minimum) / (maximum - minimum))
    if lower_is_better or metric_name in NEGATIVE_METRIC_RANGES:
        normalized = 1 - normalized
    return normalized

def _phase_category_score(category: Dict[str, Any], metric_docs: List[Dict[str, Any]]) -> float:
    metrics = category.get("metrics") or []
    combined_metric_max = category.get("combined_metric_max")
    if combined_metric_max:
        values = [
            _to_float(_metric_context_value(metric_docs, metric, nonzero=False))
            for metric in metrics
        ]
        observed = [value for value in values if value is not None]
        return 0.25 + _clamp(sum(observed) / combined_metric_max) if observed else 1.0

    primary_metrics = PHASE_PRIMARY_METRICS.get(category["name"], ())
    primary: List[float] = []
    supporting: List[float] = []
    for metric in metrics:
        strength = _metric_signal_strength(
            metric_docs, metric, lower_is_better=category.get("lower_is_better", False)
        )
        if strength is not None:
            (primary if metric in primary_metrics else supporting).append(strength)
    strongest_supporting = sorted(supporting, reverse=True)[:5]
    if not primary:
        return 0.25 + sum(strongest_supporting) / len(strongest_supporting) if strongest_supporting else 1.0
    primary_mean = sum(primary) / len(primary)
    if not strongest_supporting:
        return 0.25 + primary_mean
    supporting_mean = sum(strongest_supporting) / len(strongest_supporting)
    return 0.25 + 0.75 * primary_mean + 0.25 * supporting_mean

def _normalize_phase_distribution_items(
    items: List[Dict[str, Any]], *, round_by_remainder: bool = False
) -> List[Dict[str, Any]]:
    merged_items: Dict[str, Dict[str, Any]] = {}
    for item in items:
        category_name = str(item.get("category") or "")
        if not category_name:
            continue
        existing = merged_items.get(category_name)
        if not existing:
            merged_items[category_name] = {
                **item,
                "source_roles": [item.get("source_role")],
                "metrics": list(item.get("metrics") or []),
                "available_metrics": list(item.get("available_metrics") or []),
            }
            continue

        existing["percentage"] = float(existing.get("percentage") or 0) + float(item.get("percentage") or 0)
        existing["score"] = max(float(existing.get("score") or 0), float(item.get("score") or 0))
        source_role = item.get("source_role")
        if source_role and source_role not in existing["source_roles"]:
            existing["source_roles"].append(source_role)
        for metric in item.get("metrics") or []:
            if metric not in existing["metrics"]:
                existing["metrics"].append(metric)
        for metric_value in item.get("available_metrics") or []:
            if metric_value not in existing["available_metrics"]:
                existing["available_metrics"].append(metric_value)
        existing["source_role"] = "/".join(str(role) for role in existing["source_roles"] if role)

    items = list(merged_items.values())
    total = sum(float(item["percentage"]) for item in items) or 1.0
    if round_by_remainder and items:
        exact = [float(item["percentage"]) / total * 100 for item in items]
        whole = [math.floor(value) for value in exact]
        # Assign the leftover points without letting the last item jump ahead of a higher score.
        remainder_order = sorted(range(len(items)), key=lambda i: exact[i] - whole[i], reverse=True)
        for i in remainder_order[:100 - sum(whole)]:
            whole[i] += 1
        return [{**item, "percentage": value} for item, value in zip(items, whole)]

    normalized: List[Dict[str, Any]] = []
    rounded_total = 0
    for index, item in enumerate(items):
        if index == len(items) - 1:
            percentage = max(0, 100 - rounded_total)
        else:
            percentage = int(round((float(item["percentage"]) / total) * 100))
            rounded_total += percentage
        normalized.append({**item, "percentage": percentage})
    return normalized

def _phase_taxonomy_distribution_for_role(
    role: str,
    metric_docs: List[Dict[str, Any]],
    phase: str,
) -> List[Dict[str, Any]]:
    taxonomy_key = _taxonomy_key_for_role(role)
    categories = (PHASE_ROLE_TAXONOMY.get(taxonomy_key or "") or {}).get(phase, [])
    if not categories:
        return []

    items: List[Dict[str, Any]] = []
    scores = [_phase_category_score(category, metric_docs) for category in categories]
    for category, score in zip(categories, scores):
        metrics = category.get("metrics") or []
        primary = PHASE_PRIMARY_METRICS.get(category["name"], ())
        metrics = sorted(metrics, key=lambda metric: primary.index(metric) if metric in primary else len(primary))
        available_metrics: List[str] = []
        for metric in metrics:
            value = _phase_metric_value(metric_docs, metric)
            if value not in (None, ""):
                available_metrics.append(f"{metric}={value}")
        items.append(
            {
                "source_role": role,
                "category": category["name"],
                "score": round(score, 3),
                "description": category["description"],
                "metrics": metrics,
                "available_metrics": available_metrics[:5],
            }
        )
    calibrated = (
        PHASE_DISTRIBUTION_EXPONENT != 1.0
        and min(scores) < max(scores)
        and all(len(item["available_metrics"]) >= PHASE_DISTRIBUTION_MIN_SIGNALS for item in items)
    )
    if calibrated:
        scores = [score ** PHASE_DISTRIBUTION_EXPONENT for score in scores]
    score_total = sum(scores) or float(len(categories)) or 1.0
    for item, score in zip(items, scores):
        item["percentage"] = score / score_total
    return _normalize_phase_distribution_items(items, round_by_remainder=calibrated)

def _phase_taxonomy_distribution_sets(
    player_card: Dict[str, Any],
    metric_docs: List[Dict[str, Any]],
    phase: str,
) -> List[Dict[str, Any]]:
    selected_roles = _phase_taxonomy_roles(player_card or {})
    sets: List[Dict[str, Any]] = []
    seen_taxonomy_keys: set[str] = set()
    for role, _role_weight in selected_roles:
        taxonomy_key = _taxonomy_key_for_role(role)
        if not taxonomy_key or taxonomy_key in seen_taxonomy_keys:
            continue
        distribution = _phase_taxonomy_distribution_for_role(role, metric_docs, phase)
        if distribution:
            sets.append({"role": role, "items": distribution})
            seen_taxonomy_keys.add(taxonomy_key)
    return sets

def _metric_key(value: Any) -> str:
    return " ".join(str(value or "").strip().lower().split())

def _metric_value_from_metadata(metadata: Dict[str, Any], metric_name: str) -> Optional[Any]:
    if not isinstance(metadata, dict):
        return None

    target_key = _metric_key(metric_name)
    for raw_metric, raw_value in metadata.items():
        if _metric_key(raw_metric) == target_key:
            return raw_value

    for container_key in ("stats", "statistics", "metrics"):
        raw_stats = metadata.get(container_key)
        if not isinstance(raw_stats, list):
            continue
        for stat in raw_stats:
            if not isinstance(stat, dict):
                continue
            raw_name = stat.get("metric") or stat.get("stat") or stat.get("label") or stat.get("name")
            if _metric_key(raw_name) != target_key:
                continue
            for key in ("value", "amount", "score"):
                if stat.get(key) is not None:
                    return stat[key]
            return None

    return None

def _to_float(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    try:
        if isinstance(value, str):
            value = value.replace("%", "").strip()
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None

def _derived_metric_value(metric_name: str, metric_docs: List[Dict[str, Any]]) -> Optional[float]:
    dependencies = {
        "Shot Quality (%)": ("Expected Goals", "Shots Total"),
        "On-Target Shot Quality (%)": ("Expected Goals On Target", "Shots On Target"),
        "Goal Conversion (%)": ("Goals", "Shots Total"),
        "On-Target to Goal Conversion (%)": ("Goals", "Shots On Target"),
        "Assist Efficiency (%)": ("Assists", "Key Passes"),
        "Dribble Accuracy (%)": ("Successful Dribbles", "Dribble Attempts"),
    }
    if metric_name not in dependencies:
        return None

    numerator_metric, denominator_metric = dependencies[metric_name]
    # Both components must come from the same document snapshot.
    for doc in metric_docs or []:
        metadata = doc.get("metadata") or {}
        numerator = _to_float(_metric_value_from_metadata(metadata, numerator_metric))
        denominator = _to_float(_metric_value_from_metadata(metadata, denominator_metric))
        value = percentage(numerator, denominator)
        if value is not None:
            return round(value, 2)
    return None

def _prepare_scouting_metric_docs(
    source_docs: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    source_docs = [doc for doc in source_docs if isinstance(doc, dict)]
    metric_docs = sanitize_scouting_documents(sanitize_percentages(source_docs))
    phase_docs = [
        {
            **clean,
            "metadata": {
                **clean["metadata"],
                "_phase_covered_support": _phase_support_coverage(source.get("metadata") or {}),
            },
        }
        for source, clean in zip(source_docs, metric_docs)
    ]
    return metric_docs, phase_docs


_PHASE_DISTRIBUTION_VERSION = 3
_PHASE_SNAPSHOTS = SnapshotCache(ttl=300, limit=128)


def _phase_fingerprint(card, docs):
    inputs = [_PHASE_DISTRIBUTION_VERSION, card, docs]
    try:
        encoded = json.dumps(inputs, sort_keys=True, default=str)
    except TypeError:
        encoded = json.dumps(inputs, default=str)
    return sha256(encoded.encode()).hexdigest()


def with_phase_distributions(content_json):
    """Enrich new and cached reports using their original report metric snapshot."""
    if not isinstance(content_json, dict):
        return content_json
    content_json = dict(content_json)
    raw_docs = content_json.get("metrics_docs") or []
    card = dict(content_json.get("player_card") or {})
    fingerprint = _phase_fingerprint(card, raw_docs)
    if content_json.get("_phase_distribution_key") == fingerprint and isinstance(content_json.get("phase_distributions"), list):
        return content_json

    def prepare():
        docs, phase_docs = _prepare_scouting_metric_docs(raw_docs)
        return docs, _phase_distributions(card, phase_docs)

    docs, phases = _PHASE_SNAPSHOTS.get_or_load(fingerprint, prepare)
    cleaned_key = _phase_fingerprint(card, docs)
    return {**content_json, "metrics_docs":docs, "phase_distributions":phases, "_phase_distribution_key":cleaned_key}


def _phase_distributions(card, docs):
    card = dict(card)
    # Older mobile report cards omitted role counts; recover them from the same
    # saved metric documents enterprise uses when constructing its player card.
    for doc in docs:
        meta = doc.get("metadata") or {}
        counts = _normalized_position_counts(meta.get("position_counts"))
        if counts and not card.get("position_counts") and not card.get("positionCounts"):
            card["position_counts"] = counts
        if not card.get("primary_position_code"):
            primary = _role_short(meta.get("primary_position_code"))
            if not primary and counts:
                primary = next(iter(counts))
            if primary:
                card["primary_position_code"] = primary
    return [
        {"phase": phase, "role_views": _phase_taxonomy_distribution_sets(card, docs, phase)}
        for phase in _required_phase_names(card)
    ]
