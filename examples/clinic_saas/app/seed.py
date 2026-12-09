"""Демо-данные «Marhatovna Clinic». Все названия, цены и врачи — тестовые.

Запуск вручную: ``python -m app.seed`` (выполняется и автоматически при
первом старте, если клиники ещё нет в базе).
"""

from __future__ import annotations

import json
import random
from datetime import timedelta

from .auth import hash_password
from .booking import day_slots, now_local

SETTINGS = {
    "timezone": "Asia/Almaty",
    "booking_days_ahead": 30,
    "min_lead_minutes": 120,
    "max_active_per_phone": 3,
    "brand_ru": "Marhatovna Clinic",
    "brand_kk": "Marhatovna Clinic",
    "tagline_ru": "Клиника пластической хирургии в Алматы",
    "tagline_kk": "Алматыдағы пластикалық хирургия клиникасы",
    "hero_ru": "Естественная красота, подчёркнутая мастерством хирурга",
    "hero_kk": "Хирург шеберлігімен ашылған табиғи сұлулық",
    "about_ru": ("Мы — частная клиника пластической хирургии в Алматы. Работаем по "
                 "международным протоколам безопасности, оперируем в собственном "
                 "стационаре и сопровождаем каждого пациента от первой консультации "
                 "до полного восстановления."),
    "about_kk": ("Біз — Алматыдағы жеке пластикалық хирургия клиникасымыз. Халықаралық "
                 "қауіпсіздік хаттамалары бойынша жұмыс істейміз, өз стационарымызда "
                 "ота жасаймыз және әр пациентті алғашқы кеңестен толық сауыққанға "
                 "дейін қолдаймыз."),
    "address_ru": "г. Алматы, пр. Аль-Фараби, 77 (демо-адрес)",
    "address_kk": "Алматы қ., Әл-Фараби даңғылы, 77 (демо-мекенжай)",
    "hours_ru": "Пн–Сб 09:00–20:00, Вс — выходной",
    "hours_kk": "Дс–Сб 09:00–20:00, Жс — демалыс",
    "phone": "+7 (727) 000-00-00",
    "whatsapp": "77000000000",
    "instagram": "marhatovna.clinic",
    "email": "info@example.kz",
    "map_query": "Алматы, проспект Аль-Фараби 77",
}

# (категория ru, категория kk, название ru, название kk, описание ru, описание kk,
#  цена от, цена до, длительность ru, длительность kk)
SERVICES = [
    ("Консультация", "Кеңес", "Консультация пластического хирурга", "Пластикалық хирург кеңесі",
     "Осмотр, обсуждение пожеланий, подбор методики и план подготовки к операции.",
     "Тексеру, тілектерді талқылау, әдісті таңдау және отаға дайындық жоспары.",
     15_000, 0, "40 минут", "40 минут"),
    ("Лицо", "Бет", "Блефаропластика верхних век", "Жоғарғы қабақ блефаропластикасы",
     "Устранение нависания верхнего века, открытый и свежий взгляд.",
     "Жоғарғы қабақтың салбырауын жою, ашық әрі сергек көзқарас.",
     350_000, 450_000, "1 час", "1 сағат"),
    ("Лицо", "Бет", "Круговая блефаропластика", "Айналмалы блефаропластика",
     "Коррекция верхних и нижних век: убирает грыжи, мешки и избыток кожи.",
     "Жоғарғы және төменгі қабақты түзету: майлы жарықтарды, қапшықтарды жояды.",
     650_000, 850_000, "2–2,5 часа", "2–2,5 сағат"),
    ("Лицо", "Бет", "SMAS-лифтинг лица и шеи", "Бет пен мойынның SMAS-лифтингі",
     "Глубокая подтяжка мышечно-апоневротического слоя: чёткий овал лица на годы.",
     "Бұлшықет-апоневроз қабатын терең тарту: бет сопақшасы ұзақ жылдарға айқын.",
     1_500_000, 2_500_000, "4–5 часов", "4–5 сағат"),
    ("Лицо", "Бет", "Ринопластика", "Ринопластика",
     "Коррекция формы и размера носа с сохранением дыхательной функции.",
     "Тыныс алу қызметін сақтай отырып, мұрынның пішіні мен көлемін түзету.",
     900_000, 1_600_000, "2–3 часа", "2–3 сағат"),
    ("Лицо", "Бет", "Отопластика", "Отопластика",
     "Коррекция формы и положения ушных раковин.",
     "Құлақ қалқанының пішіні мен орналасуын түзету.",
     400_000, 550_000, "1–1,5 часа", "1–1,5 сағат"),
    ("Тело", "Дене", "Липосакция (1 зона)", "Липосакция (1 аймақ)",
     "Удаление локальных жировых отложений: живот, бока, бёдра, подбородок.",
     "Жергілікті май жиналуын жою: іш, бүйір, сан, иек.",
     450_000, 700_000, "1–2 часа", "1–2 сағат"),
    ("Тело", "Дене", "Абдоминопластика", "Абдоминопластика",
     "Подтяжка передней брюшной стенки, устранение излишков кожи после родов и похудения.",
     "Іштің алдыңғы қабырғасын тарту, босанудан және арықтаудан кейінгі артық терін жою.",
     1_200_000, 1_800_000, "3–4 часа", "3–4 сағат"),
    ("Грудь", "Кеуде", "Маммопластика (увеличение)", "Маммопластика (үлкейту)",
     "Увеличение груди сертифицированными имплантами премиум-класса.",
     "Сертификатталған премиум-класс импланттармен кеудені үлкейту.",
     1_400_000, 2_000_000, "1,5–2 часа", "1,5–2 сағат"),
]

# (имя ru, имя kk, должность ru, должность kk, био ru, био kk, стаж, дни, услуги по индексу)
DOCTORS = [
    ("Ахметова Динара Маратовна", "Ахметова Динара Маратқызы",
     "Пластический хирург, к.м.н.", "Пластикалық хирург, м.ғ.к.",
     "Специализируется на омоложении лица: SMAS-лифтинг, блефаропластика, ринопластика. "
     "Стажировки в Южной Корее и Италии.",
     "Бетті жасарту маманы: SMAS-лифтинг, блефаропластика, ринопластика. "
     "Оңтүстік Корея мен Италияда тағылымдамадан өткен.",
     15, "1,2,3,4,5", [0, 1, 2, 3, 4]),
    ("Сейткали Нурлан Ерланович", "Сейткали Нұрлан Ерланұлы",
     "Пластический хирург, хирург высшей категории", "Пластикалық хирург, жоғары санатты хирург",
     "Контурная пластика тела: липосакция, абдоминопластика, маммопластика. "
     "Более 2000 успешных операций.",
     "Дененің контурлық пластикасы: липосакция, абдоминопластика, маммопластика. "
     "2000-нан астам сәтті ота.",
     12, "2,3,4,5,6", [0, 6, 7, 8]),
    ("Ким Елена Викторовна", "Ким Елена Викторовна",
     "Пластический хирург", "Пластикалық хирург",
     "Деликатная хирургия лица: блефаропластика, отопластика, липосакция подбородка.",
     "Беттің нәзік хирургиясы: блефаропластика, отопластика, иек липосакциясы.",
     9, "1,3,5,6", [0, 1, 2, 5, 6]),
]


def seed_demo(db, slug: str = "marhatovna", plan: str = "pro") -> int:
    existing = db.one("SELECT id FROM tenants WHERE slug = ?", slug)
    if existing:
        return existing["id"]
    with db.tx():
        c = db.conn
        tid = c.execute("INSERT INTO tenants(slug, name, plan, settings) VALUES (?,?,?,?)",
                        (slug, SETTINGS["brand_ru"], plan, json.dumps(SETTINGS, ensure_ascii=False))).lastrowid
        service_ids = []
        for i, s in enumerate(SERVICES):
            service_ids.append(c.execute(
                "INSERT INTO services(tenant_id, category_ru, category_kk, name_ru, name_kk, desc_ru, "
                "desc_kk, price_from, price_to, duration_ru, duration_kk, sort) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (tid, *s, i)).lastrowid)
        doctor_ids = []
        for i, (n_ru, n_kk, t_ru, t_kk, b_ru, b_kk, exp, days, svc) in enumerate(DOCTORS):
            did = c.execute(
                "INSERT INTO doctors(tenant_id, name_ru, name_kk, title_ru, title_kk, bio_ru, bio_kk, "
                "experience, work_days, work_start, work_end, break_start, break_end, slot_minutes, sort) "
                "VALUES (?,?,?,?,?,?,?,?,?,'10:00','18:00','13:00','14:00',40,?)",
                (tid, n_ru, n_kk, t_ru, t_kk, b_ru, b_kk, exp, days, i)).lastrowid
            doctor_ids.append(did)
            for si in svc:
                c.execute("INSERT INTO doctor_services VALUES (?,?)", (did, service_ids[si]))

        users = [
            ("admin", "admin", "Администратор", "admin123", None),
            ("surgeon", "ahmetova", "Ахметова Д. М.", "surgeon123", doctor_ids[0]),
            ("surgeon", "seitkali", "Сейткали Н. Е.", "surgeon123", doctor_ids[1]),
            ("surgeon", "kim", "Ким Е. В.", "surgeon123", doctor_ids[2]),
            ("client", "+77010000000", "Айгерим (демо-клиент)", "client123", None),
        ]
        for role, login, name, pw, did in users:
            c.execute("INSERT INTO users(tenant_id, role, login, name, password_hash, doctor_id) "
                      "VALUES (?,?,?,?,?,?)", (tid, role, login, name, hash_password(pw), did))

    # Немного занятых слотов, чтобы календарь выглядел живым.
    tenant = {"id": tid, "settings": SETTINGS}
    rnd = random.Random(42)
    names = ["Алия", "Мадина", "Жанна", "Асель", "Сабина", "Карина", "Дана", "Айжан"]
    today = now_local(tenant).date()
    for did in doctor_ids:
        doctor = db.one("SELECT * FROM doctors WHERE id = ?", did)
        sids = [r["service_id"] for r in db.all("SELECT service_id FROM doctor_services WHERE doctor_id = ?", did)]
        for k in range(1, 15):
            day = (today + timedelta(days=k)).isoformat()
            free = [s["time"] for s in day_slots(db, tenant, doctor, day) if s["status"] == "free"]
            for t in rnd.sample(free, k=min(len(free), rnd.randint(1, 5))):
                db.run("INSERT INTO appointments(tenant_id, doctor_id, service_id, date, time, name, phone, "
                       "source, consent_at) VALUES (?,?,?,?,?,?,?,'admin',datetime('now'))",
                       tid, did, rnd.choice(sids), day, t, rnd.choice(names),
                       f"+7701{rnd.randint(1000000, 9999999)}")
    seed_consultations(db, {"id": tid, "slug": slug}, doctor_ids, service_ids)
    seed_recoveries(db, {"id": tid, "slug": slug, "settings": SETTINGS}, doctor_ids, service_ids)
    seed_documents(db, {"id": tid, "slug": slug, "name": SETTINGS["brand_ru"], "settings": SETTINGS}, doctor_ids, service_ids)
    seed_waitlist_video(db, {"id": tid, "slug": slug, "name": SETTINGS["brand_ru"], "settings": SETTINGS}, doctor_ids, service_ids)
    return tid


def _demo_image(seed: int) -> bytes:
    """Абстрактная картинка-заглушка вместо фото пациента (реальных фото в демо нет)."""
    import io
    from PIL import Image, ImageDraw
    w, h = 900, 1200
    img = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(img)
    a, b = [(236, 222, 205), (214, 190, 168)], [(226, 214, 200), (190, 165, 140)]
    top, bottom = (a if seed % 2 else b)
    for y in range(h):
        k = y / h
        d.line([(0, y), (w, y)], fill=tuple(int(top[i] + (bottom[i] - top[i]) * k) for i in range(3)))
    d.ellipse([w * .22, h * .18, w * .78, h * .72], outline=(160, 130, 100), width=6)
    d.text((w / 2 - 60, h * .82), f"DEMO {seed}", fill=(120, 95, 70))
    out = io.BytesIO()
    img.save(out, "JPEG", quality=85)
    return out.getvalue()


def seed_consultations(db, tenant: dict, doctor_ids: list[int], service_ids: list[int]) -> None:
    from . import consult
    consult.ensure_schema(db)
    client = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = '+77010000000'", tenant["id"])
    surgeon = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = 'kim'", tenant["id"])
    c1 = consult.create(db, tenant, client=client, name=client["name"], phone=client["login"],
                        description="Здравствуйте! Нависают верхние веки, взгляд стал уставшим. "
                                    "Подойдёт ли мне блефаропластика и можно ли без общего наркоза?",
                        service_id=service_ids[1], doctor_id=doctor_ids[2], lang="ru",
                        photos=[_demo_image(1), _demo_image(2)])
    consult.add_message(db, consult.get(db, tenant, c1), author="staff", user=surgeon,
                        text="Здравствуйте, Айгерим! По фото видно избыток кожи верхнего века — обычно в таких "
                             "случаях хорошо помогает блефаропластика верхних век, её часто делают под местной "
                             "анестезией. Окончательно скажу после очного осмотра: приглашаю на консультацию, "
                             "возьмите с собой результаты анализов, если есть.")
    other = db.run("INSERT INTO users(tenant_id, role, login, name, password_hash) VALUES (?, 'client', ?, ?, ?)",
                   tenant["id"], "+77020000000", "Мадина (демо)", hash_password("client123"))
    consult.create(db, tenant, client=db.one("SELECT * FROM users WHERE id = ?", other), name="Мадина (демо)",
                   phone="+77020000000", description="Хочу убрать второй подбородок. Какая операция подойдёт "
                   "и сколько длится восстановление?", service_id=None, doctor_id=None, lang="ru",
                   photos=[_demo_image(3)])


def seed_recoveries(db, tenant: dict, doctor_ids: list[int], service_ids: list[int]) -> None:
    """Демо: Айгерим восстанавливается после блефаропластики, у Мадины тревожная отметка."""
    import json
    from . import consult, recovery
    recovery.ensure_schema(db)
    today = recovery.today(tenant)
    kim = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = 'kim'", tenant["id"])
    aigerim = db.one("SELECT id FROM users WHERE tenant_id = ? AND login = '+77010000000'", tenant["id"])["id"]
    madina = db.one("SELECT id FROM users WHERE tenant_id = ? AND login = '+77020000000'", tenant["id"])["id"]

    r1 = recovery.create(db, tenant, client_id=aigerim, doctor_id=doctor_ids[2], service_id=service_ids[1],
                         surgery_date=(today - timedelta(days=5)).isoformat(), created_by=kim["id"],
                         instructions="Первые 3 дня — холодные компрессы по 10 минут каждый час. Спать на высокой "
                                      "подушке. Не наклоняться и не поднимать тяжёлое 2 недели. Глазные капли — "
                                      "3 раза в день. Швы не мочить до снятия.")
    db.run("UPDATE recovery_milestones SET done = 1 WHERE recovery_id = ? AND due_date <= ?", r1, today.isoformat())
    diary = [(4, 6, 3, 37.2, "Отёк сильный, глаза плохо открываются"), (3, 5, 2, 37.0, ""),
             (2, 3, 2, 36.8, "Синяки желтеют"), (1, 2, 1, 36.6, "Стало намного легче")]
    for ago, pain, swell, temp, note in diary:
        cid = db.run("INSERT INTO recovery_checkins(recovery_id, day, pain, swelling, temperature, note, created_at) "
                     "VALUES (?,?,?,?,?,?, datetime('now', ?))", r1, (today - timedelta(days=ago)).isoformat(),
                     pain, swell, temp, note, f"-{ago} days")
        if ago in (4, 2, 1):  # фото анфас в разные дни — для сравнения «было / стало»
            full, thumb, w, h = consult.process_image(_demo_image(10 + ago))
            db.run("INSERT INTO recovery_photos(tenant_id, recovery_id, checkin_id, file, width, height, angle) "
                   "VALUES (?,?,?,?,?,?, 'front')", tenant["id"], r1, cid, consult.write_files(tenant, full, thumb), w, h)
        if ago == 2:
            recovery.reply(db, cid, r1, kim, "Всё идёт по плану: жёлтые синяки — хороший знак. "
                                              "Продолжайте капли, ждём вас на снятие швов.")

    # Прошлая операция Айгерим: маммопластика полгода назад — паспорт импланта и оценки результата.
    from . import medcard
    medcard.ensure_schema(db)
    seitkali = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = 'seitkali'", tenant["id"])
    past = (today - timedelta(days=185)).isoformat()
    r0 = db.run("INSERT INTO recoveries(tenant_id, client_id, doctor_id, service_id, surgery_date, instructions, status, "
                "created_by) VALUES (?,?,?,?,?,?, 'finished', ?)", tenant["id"], aigerim, doctor_ids[1], service_ids[8],
                past, "Компрессионный бюстгальтер 6 недель.", seitkali["id"])
    for days, ru, kk in recovery.DEFAULT_MILESTONES:
        db.run("INSERT INTO recovery_milestones(recovery_id, title_ru, title_kk, due_date, done) VALUES (?,?,?,?,1)",
               r0, ru, kk, (today - timedelta(days=185 - days)).isoformat())
    for month, score, comment in ((1, 8, "Отёк ещё есть, но форма нравится"), (3, 10, "Очень довольна результатом!")):
        db.run("INSERT INTO outcome_ratings(recovery_id, month, score, comment) VALUES (?,?,?,?)", r0, month, score, comment)
    for side in ("left", "right"):
        db.run("INSERT INTO implants(tenant_id, client_id, recovery_id, doctor_id, surgery_date, kind, manufacturer, model, "
               "size, side, serial, created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", tenant["id"], aigerim, r0,
               doctor_ids[1], past, "Грудной имплант", "DemoMed (демо)", "Round Smooth", "300 cc", side,
               f"LOT-2026-0{'41' if side == 'left' else '42'}", seitkali["id"])
    medcard.save_health(db, tenant, aigerim, {
        "conditions": ["thyroid"], "smoking": "no", "anticoagulants": "no", "pregnancy": "no",
        "medications": "Эутирокс 50 мкг утром", "allergies": "Пенициллин", "prev_surgeries": "Маммопластика (2026), наркоз перенесла хорошо",
        "height": "165", "weight": "58"})

    r2 = recovery.create(db, tenant, client_id=madina, doctor_id=doctor_ids[1], service_id=service_ids[6],
                         surgery_date=(today - timedelta(days=3)).isoformat(), created_by=seitkali["id"],
                         instructions="Компрессионное бельё носить круглосуточно 4 недели. Пить 2 литра воды в день.")
    db.run("INSERT INTO recovery_checkins(recovery_id, day, pain, swelling, temperature, flags, note, alert) "
           "VALUES (?,?,?,?,?,?,?,1)", r2, (today - timedelta(days=1)).isoformat(), 6, 2, 38.3,
           json.dumps(["fever"]), "Вечером знобит, температура 38,3")


if __name__ == "__main__":
    from .db import Database
    print("tenant id:", seed_demo(Database()))


def seed_documents(db, tenant: dict, doctor_ids: list[int], service_ids: list[int]) -> None:
    """Демо: у Айгерим подписанное согласие и принятая смета на блефаропластику,
    а на ринопластику — новая смета и согласие, которые ждут её решения."""
    from . import documents
    documents.ensure_schema(db)
    aigerim = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = '+77010000000'", tenant["id"])
    staff = {u["login"]: u["id"] for u in db.all("SELECT id, login FROM users WHERE tenant_id = ?", tenant["id"])}
    svc = {r["id"]: r for r in db.all("SELECT * FROM services WHERE tenant_id = ?", tenant["id"])}
    doc = {r["id"]: r for r in db.all("SELECT * FROM doctors WHERE tenant_id = ?", tenant["id"])}

    def add(service_id, doctor_id, author, *, est_status, con_signed, ago):
        s, d = svc[service_id], doc[doctor_id]
        items, total = documents.clean_items(documents.default_items(s))
        db.run("INSERT INTO estimates(tenant_id, client_id, doctor_id, service_id, title, items, total, valid_until, notes, "
               "status, created_by, created_at, decided_at) VALUES (?,?,?,?,?,?,?, date('now', ?),?,?,?, datetime('now', ?), ?)",
               tenant["id"], aigerim["id"], doctor_id, service_id, "Смета: " + s["name_ru"],
               json.dumps(items, ensure_ascii=False), total, f"{30 - ago} days",
               "Оплата частями: 30% при записи на операцию, остальное — в день операции. Повторные осмотры входят в стоимость.",
               est_status, author, f"-{ago} days", None)
        if est_status == "accepted":
            db.run("UPDATE estimates SET decided_at = datetime('now', ?) WHERE id = last_insert_rowid()", f"-{ago - 1} days")
        title = "Информированное добровольное согласие: " + s["name_ru"]
        body = documents.consent_text(tenant, patient=aigerim["name"], procedure=s["name_ru"], doctor=d["name_ru"])
        cid = db.run("INSERT INTO consents(tenant_id, client_id, doctor_id, service_id, title, body, body_hash, created_by, created_at) "
                     "VALUES (?,?,?,?,?,?,?,?, datetime('now', ?))", tenant["id"], aigerim["id"], doctor_id, service_id,
                     title, body, documents.text_hash(title, body), author, f"-{ago} days")
        if con_signed:
            db.run("UPDATE consents SET status = 'signed', signed_at = datetime('now', ?), signed_name = ?, signed_ip = '95.56.12.34', "
                   "signed_ua = 'demo' WHERE id = ?", f"-{ago - 1} days", aigerim["name"], cid)

    add(service_ids[1], doctor_ids[2], staff["kim"], est_status="accepted", con_signed=True, ago=8)
    add(service_ids[4], doctor_ids[0], staff["ahmetova"], est_status="sent", con_signed=False, ago=1)


def seed_waitlist_video(db, tenant: dict, doctor_ids: list[int], service_ids: list[int]) -> None:
    """Демо: Мадина ждёт окно к Ахметовой; у Айгерим — видеоконсультация (она живёт не в Алматы)."""
    from . import booking, video, waitlist
    waitlist.ensure_schema(db)
    video.ensure_schema(db)
    today = booking.now_local(tenant).date()
    madina = db.one("SELECT id FROM users WHERE tenant_id = ? AND login = '+77020000000'", tenant["id"])["id"]
    db.run("INSERT INTO waitlist(tenant_id, client_id, doctor_id, service_id, date_from, date_to, note) VALUES (?,?,?,?,?,?,?)",
           tenant["id"], madina, doctor_ids[0], service_ids[0], today.isoformat(), (today + timedelta(days=14)).isoformat(),
           "Лучше после 15:00")
    aigerim = db.one("SELECT * FROM users WHERE tenant_id = ? AND login = '+77010000000'", tenant["id"])
    doc = booking.get_doctor(db, tenant, doctor_ids[0])
    for k in range(2, 12):
        day = (today + timedelta(days=k)).isoformat()
        free = [x["time"] for x in booking.day_slots(db, tenant, doc, day, for_staff=True) if x["status"] == "free"]
        if free:
            a = booking.create_appointment(db, tenant, doctor_id=doc["id"], service_id=service_ids[0], day=day,
                                           time_=free[-1], name=aigerim["name"], phone=aigerim["login"],
                                           client_id=aigerim["id"], source="admin", for_staff=True,
                                           comment="Живу в Шымкенте — удобнее по видео")
            video.set_video(db, tenant, a["id"], True)
            break
