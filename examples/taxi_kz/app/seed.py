"""Демо-данные: 3 города, тарифы, таксопарки, водители. Всё вымышленное."""

from __future__ import annotations

from .auth import hash_password

CITIES = [
    ("almaty", "Алматы", "Алматы", 43.2389, 76.8897),
    ("astana", "Астана", "Астана", 51.1282, 71.4304),
    ("shymkent", "Шымкент", "Шымкент", 42.3417, 69.5901),
]

# code, ru, kk, base, per_km, per_min, min_fare, free_wait, wait_per_min, seats
TARIFFS = {
    "almaty": [
        ("econom", "Эконом", "Эконом", 400, 110, 20, 700, 3, 40, 4),
        ("comfort", "Комфорт", "Жайлы", 550, 140, 25, 990, 5, 50, 4),
        ("business", "Бизнес", "Бизнес", 1200, 260, 45, 2500, 10, 90, 4),
        ("minivan", "Минивэн", "Минивэн", 900, 180, 30, 1700, 5, 60, 7),
    ],
    "astana": [
        ("econom", "Эконом", "Эконом", 400, 105, 20, 700, 3, 40, 4),
        ("comfort", "Комфорт", "Жайлы", 550, 135, 25, 990, 5, 50, 4),
        ("business", "Бизнес", "Бизнес", 1200, 250, 45, 2500, 10, 90, 4),
        ("minivan", "Минивэн", "Минивэн", 900, 175, 30, 1700, 5, 60, 7),
    ],
    "shymkent": [
        ("econom", "Эконом", "Эконом", 300, 90, 15, 550, 3, 30, 4),
        ("comfort", "Комфорт", "Жайлы", 450, 115, 20, 800, 5, 40, 4),
    ],
}

PLACES = {
    "almaty": [
        ("Аэропорт Алматы", "Алматы әуежайы", 43.3521, 77.0405),
        ("Вокзал Алматы-2", "Алматы-2 вокзалы", 43.2707, 76.9408),
        ("Площадь Республики", "Республика алаңы", 43.2383, 76.9456),
        ("Медеу", "Медеу", 43.1575, 77.0590),
        ("Улица Жибек Жолы (Арбат)", "Жібек Жолы көшесі (Арбат)", 43.2617, 76.9452),
        ("КазНУ им. аль-Фараби", "Әл-Фараби атындағы ҚазҰУ", 43.2250, 76.9236),
        ("Кок-Тобе", "Көктөбе", 43.2329, 76.9757),
    ],
    "astana": [
        ("Аэропорт Астана", "Астана әуежайы", 51.0222, 71.4669),
        ("Монумент «Байтерек»", "«Бәйтерек» монументі", 51.1283, 71.4305),
        ("Вокзал Нурлы Жол", "Нұрлы Жол вокзалы", 51.1131, 71.5317),
        ("Площадь Независимости", "Тәуелсіздік алаңы", 51.1222, 71.4706),
        ("ЭКСПО", "ЭКСПО", 51.0890, 71.4155),
    ],
    "shymkent": [
        ("Аэропорт Шымкент", "Шымкент әуежайы", 42.3642, 69.4789),
        ("Ж/д вокзал Шымкент", "Шымкент теміржол вокзалы", 42.3011, 69.5875),
        ("Дендропарк", "Дендросаябақ", 42.3197, 69.5956),
    ],
}

PARKS = [  # city, name, bin, phone, commission
    ("almaty", "Алатау Трансфер (демо)", "000000000001", "+7 727 000 00 01", 10),
    ("almaty", "Жол Серігі (демо)", "000000000002", "+7 727 000 00 02", 8),
    ("astana", "Есіл Такси (демо)", "000000000003", "+7 717 000 00 03", 10),
]

# phone, name, park, make, model, color_ru, color_kk, plate, year, classes, bot, (lat, lng)
DRIVERS = [
    ("+77011111111", "Ерлан Сапаров", 0, "Hyundai", "Elantra", "белый", "ақ", "101 AAA 02",
     2021, "econom,comfort", 0, (43.2420, 76.9050)),
    ("+77012222201", "Айдос Нурланов", 0, "Toyota", "Camry", "чёрный", "қара", "202 BBB 02",
     2022, "econom,comfort,business", 1, (43.2450, 76.9300)),
    ("+77012222202", "Мария Ким", 0, "Kia", "K5", "серый", "сұр", "303 CCC 02",
     2021, "econom,comfort", 1, (43.2300, 76.9100)),
    ("+77012222203", "Бауыржан Оспанов", 1, "Chevrolet", "Cobalt", "белый", "ақ", "404 DDD 02",
     2020, "econom", 1, (43.2550, 76.9000)),
    ("+77012222204", "Тимур Ахметов", 1, "Hyundai", "Staria", "серебристый", "күміс", "505 EEE 02",
     2023, "econom,minivan", 1, (43.2380, 76.8800)),
    ("+77012222205", "Дана Жумабекова", 1, "Lada", "Vesta", "синий", "көк", "606 FFF 02",
     2022, "econom", 1, (43.2200, 76.8700)),
    ("+77013333301", "Арман Касымов", 2, "Toyota", "Corolla", "белый", "ақ", "707 GGG 01",
     2021, "econom,comfort", 1, (51.1300, 71.4400)),
    ("+77013333302", "Олжас Бекетов", 2, "Hyundai", "Sonata", "чёрный", "қара", "808 HHH 01",
     2022, "econom,comfort", 1, (51.1200, 71.4500)),
]


def seed_demo(db) -> None:
    if db.one("SELECT 1 FROM cities LIMIT 1"):
        return
    with db.tx():
        city_ids = {}
        for slug, ru, kk, lat, lng in CITIES:
            city_ids[slug] = db.run("INSERT INTO cities(slug, name_ru, name_kk, lat, lng) "
                                    "VALUES (?,?,?,?,?)", slug, ru, kk, lat, lng)
        for slug, rows in TARIFFS.items():
            for i, (code, ru, kk, base, km, mn, mf, fw, wpm, seats) in enumerate(rows):
                db.run("INSERT INTO tariffs(city_id, code, name_ru, name_kk, base, per_km, per_min, "
                       "min_fare, free_wait_min, wait_per_min, seats, sort) "
                       "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                       city_ids[slug], code, ru, kk, base, km, mn, mf, fw, wpm, seats, i)
        for slug, rows in PLACES.items():
            for ru, kk, lat, lng in rows:
                db.run("INSERT INTO places(city_id, name_ru, name_kk, lat, lng) VALUES (?,?,?,?,?)",
                       city_ids[slug], ru, kk, lat, lng)
        park_ids = []
        for slug, name, bin_, phone, pct in PARKS:
            park_ids.append(db.run("INSERT INTO parks(city_id, name, bin, phone, commission_pct) "
                                   "VALUES (?,?,?,?,?)", city_ids[slug], name, bin_, phone, pct))
        driver_pw = hash_password("driver123")
        for (phone, name, park_i, make, model, c_ru, c_kk, plate, year, classes, bot,
             (lat, lng)) in DRIVERS:
            city = PARKS[park_i][0]
            uid = db.run("INSERT INTO users(role, login, name, password_hash, park_id, city_id, bot) "
                         "VALUES ('driver',?,?,?,?,?,?)", phone, name, driver_pw,
                         park_ids[park_i], city_ids[city], bot)
            db.run("INSERT INTO cars(driver_id, park_id, make, model, color_ru, color_kk, plate, "
                   "year, classes) VALUES (?,?,?,?,?,?,?,?,?)", uid, park_ids[park_i], make,
                   model, c_ru, c_kk, plate, year, classes)
            db.run("INSERT INTO driver_state(driver_id, online, lat, lng, updated_at) "
                   "VALUES (?, 0, ?, ?, datetime('now'))", uid, lat, lng)
        db.run("INSERT INTO users(role, login, name, password_hash, city_id) "
               "VALUES ('admin', 'admin', 'Администратор платформы', ?, ?)",
               hash_password("admin123"), city_ids["almaty"])
        db.run("INSERT INTO users(role, login, name, password_hash, park_id, city_id) "
               "VALUES ('park', 'alatau', 'Диспетчер «Алатау Трансфер»', ?, ?, ?)",
               hash_password("park123"), park_ids[0], city_ids["almaty"])
