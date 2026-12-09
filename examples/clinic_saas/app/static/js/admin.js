/* Панель клиники: администратор и хирурги. */
(() => {
  // ---------- Переводы ----------
  const L = {
    ru: {
      panel_title: "Панель клиники", login: "Логин", password: "Пароль", sign_in: "Войти", logout: "Выйти",
      open_site: "Сайт", role_admin: "Администратор", role_surgeon: "Хирург", bad_login: "Неверный логин или пароль",
      no_access: "У этой учётной записи нет доступа к панели",
      nav_schedule: "Расписание", nav_clients: "Клиенты", nav_consult: "Фото-консультации", nav_services: "Услуги и цены",
      nav_doctors: "Врачи", nav_users: "Сотрудники", nav_settings: "Настройки",
      st_today: "записей сегодня", st_week: "записей на 7 дней", st_new: "новых онлайн за сутки",
      today: "Сегодня", all_doctors: "Все врачи", close_clinic: "Закрыть клинику на день", open_clinic: "Открыть клинику",
      workday: "Рабочий день", day_off: "Выходной по графику", day_closed: "День закрыт", day_opened: "Открыт вручную",
      clinic_closed: "Клиника закрыта", no_slots: "Нет приёма", free: "Свободно", closed: "Закрыто", past: "Прошло",
      extra: "доп.", close_day: "Закрыть день", open_day: "Открыть день (выходной)", reset_day: "Вернуть по графику",
      add_slot: "Добавить слот", other_day: "Отменённые и завершённые за день",
      book_client: "Записать клиента", close_slot: "Закрыть слот", open_slot: "Открыть слот", remove_slot: "Убрать доп. слот",
      reason: "Причина (необязательно)", name: "Имя", phone: "Телефон", service: "Услуга", doctor: "Врач",
      comment: "Комментарий клиента", staff_note: "Заметка клиники (клиент не видит)", save: "Сохранить", cancel: "Отмена",
      close: "Закрыть", date: "Дата", time: "Время", status: "Статус", source: "Источник",
      src_online: "сайт", src_admin: "администратор", src_assistant: "AI-ассистент",
      status_booked: "Активна", status_done: "Пришёл", status_no_show: "Не пришёл", status_cancelled: "Отменена",
      mark_done: "Пришёл", mark_no_show: "Не пришёл", reschedule: "Перенести", cancel_appt: "Отменить запись",
      restore: "Восстановить", confirm_cancel: "Отменить эту запись?", pick_time: "Выберите новое время",
      no_free: "Нет свободного времени", history: "История", account: "Есть кабинет", no_account: "Без кабинета",
      search: "Поиск по имени или телефону", visits: "Записей", last_visit: "Последний визит", next_visit: "Следующий",
      no_clients: "Клиентов пока нет", consult_soon: "Фото-консультации появятся на шаге 4: клиенты загружают фото, хирург отвечает здесь.",
      consult_plan: "Недоступно на вашем тарифе", add: "Добавить", edit: "Редактировать", active: "Активна", hidden: "Скрыта",
      category: "Категория", title_svc: "Название", description: "Описание", price_from: "Цена от, ₸", price_to: "Цена до, ₸ (0 — «от»)",
      duration: "Длительность", sort: "Порядок", show_on_site: "Показывать на сайте", doctors_do: "Какие врачи проводят",
      full_name: "ФИО", position: "Должность", bio: "О враче", experience: "Стаж, лет", schedule: "График приёма",
      work_days: "Рабочие дни", work_from: "Начало", work_to: "Конец", break_from: "Перерыв с", break_to: "Перерыв до",
      slot_len: "Длина слота, мин", services_do: "Какие услуги проводит", photo: "Фото", upload_photo: "Загрузить фото",
      doctor_active: "Работает (показывать на сайте)", role: "Роль", linked_doctor: "Врач (для хирурга)",
      new_password: "Новый пароль (оставьте пустым, чтобы не менять)", user_active: "Доступ разрешён",
      clinic: "Клиника", texts: "Тексты сайта", contacts: "Контакты", rules: "Правила записи", plan: "Тариф",
      brand: "Название", tagline: "Подзаголовок", hero: "Главный заголовок", about: "О клинике", address: "Адрес",
      hours: "Часы работы", days_ahead: "Запись открыта на, дней", lead: "Не раньше чем за, мин", max_active: "Активных записей на номер",
      current_plan: "Текущий тариф", per_month: "₸/мес", unlimited: "без ограничений", doctors_lim: "врачей", staff_lim: "сотрудников",
      f_site: "Сайт", f_booking: "Онлайн-запись", f_cabinet: "Кабинет клиента", f_admin_panel: "Панель клиники",
      nav_docs: "Сметы и согласия", dc_estimates: "Сметы", dc_consents: "Согласия", dc_new_estimate: "Смета", dc_new_consent: "Согласие",
      dc_est_hint: "Смета «под ключ»: операция, анестезия, анализы, стационар, бельё и осмотры — пациент видит итог заранее и принимает его в кабинете.",
      dc_con_hint: "Информированное согласие: пациент читает текст в кабинете и подписывает — ФИО и пароль. Сохраняются время, IP и отпечаток текста.",
      dc_doc: "Документ", dc_date: "Дата", dc_empty: "Документов пока нет", dc_auto_items: "Позиции заполнятся автоматически — проверьте цены и отправьте пациенту.",
      dc_create: "Создать", dc_item: "Позиция", dc_qty: "Кол-во", dc_price: "Цена, ₸", dc_add_row: "Строка", dc_total: "Итого", dc_valid: "Действительна до",
      dc_notes: "Примечание для пациента", dc_notes_ph: "Что входит, что оплачивается отдельно, условия оплаты…", dc_send_patient: "Отправить пациенту",
      dc_resend: "Сохранить и отправить", dc_print: "Печать", dc_sent: "Отправлено в кабинет пациента", dc_delete_confirm: "Удалить документ?",
      dc_fill_tpl: "Заполнить по шаблону", dc_text: "Текст согласия", dc_signed_by: "Подписал(а)", dc_delete: "Удалить",
      dc_legal: "Шаблон — пример. Утвердите текст со своим юристом. Подпись: ФИО + пароль кабинета; подписание через SMS/eGov можно подключить позже.",
      dc_st_draft: "Черновик", dc_st_sent: "Ждёт решения", dc_st_accepted: "Принята", dc_st_declined: "Есть вопрос", dc_st_pending: "Ждёт подписи", dc_st_signed: "Подписано",
      f_recovery: "Дневник восстановления", f_documents: "Сметы и согласия",
      nav_waitlist: "Лист ожидания", wl_hint: "Пациенты ждут окно. Когда запись отменяют или переносят, свободное время автоматически предлагается им в личном кабинете — кто первый нажал, тот записан.",
      wl_period: "Период", wl_offers: "Предложено", wl_any: "Любая услуга", wl_any_doctor: "Любой врач", wl_booked: "Записан(а)", wl_none: "пока нет окон",
      wl_empty: "Сейчас никто не ждёт", wl_del_confirm: "Убрать пациента из листа ожидания?", src_waitlist: "лист ожидания",
      video: "Видео", video_open: "Открыть комнату", video_send: "Отправить в WhatsApp", video_on: "Сделать видеоконсультацией", video_off: "Убрать видео",
      video_wa: "Здравствуйте! Ссылка на видеоконсультацию:",
      sum_btn: "Сводка для хирурга", sum_title: "Сводка заявки", sum_ai: "AI", sum_basic: "по шаблону",
      sum_note: "Сводка только собирает сказанное пациентом и данные анкеты — без диагнозов. Фото во внешний AI не отправляются.",
      q_dark: "темно", q_bright: "пересвет", q_blurry: "нечётко", q_small: "маленькое",
      nav_reports: "Отчёты", rep_days: "дн.", rep_send_tg: "Недельный отчёт в Telegram", rep_sent: "Отчёт отправлен в Telegram",
      rep_bookings: "записей", rep_done: "приёмов прошло", rep_h: "ч", rep_reply: "среднее время ответа на фото-консультацию",
      rep_accepted_sum: "сумма принятых смет", rep_funnel: "Воронка: от заявки до операции", rep_sources: "Откуда записи",
      rep_f_consult: "Фото-консультации", rep_f_consult_answered: "Отвечено", rep_f_consult_booked: "Записались после",
      rep_f_estimate_sent: "Сметы отправлены", rep_f_estimate_accepted: "Сметы приняты", rep_f_consent_signed: "Согласия подписаны",
      rep_f_surgeries: "Операции", rep_funnel_note: "Видно, на каком шаге теряются пациенты.",
      rep_cancelled: "отменено", rep_no_show: "не пришли", rep_waitlist: "лист ожидания: ждали / записались",
      rep_surgeons: "Хирурги", rep_visits: "Приёмы", rep_surg: "Операции", rep_answers: "Ответы", rep_alerts: "Тревоги",
      rep_rating: "Оценка результата", rep_rating_note: "Оценка — средняя оценка пациентов через 1, 3 и 6 месяцев после операции (за всё время).",
      tg_help: "Уведомления о новых записях, консультациях, тревожных отметках, сметах и подписях — и отчёт каждый понедельник в 9:00. Добавьте бота клиники в чат, узнайте ID чата и вставьте сюда.",
      tg_no_token: "На сервере не задан TELEGRAM_BOT_TOKEN — добавьте его в Render → Environment.", tg_chat: "ID чата Telegram",
      tg_test: "Сохранить и проверить", tg_ok: "Тестовое сообщение отправлено",
      f_photo_consult: "Фото-консультации", f_ai_assistant: "AI-ассистент", f_custom_domain: "Свой домен",
      f_analytics: "Аналитика", f_api_access: "API",
      c_all: "Все", c_new: "Ждут ответа", c_answered: "Отвечено", c_closed: "Завершены",
      c_empty: "Заявок нет", c_photos: "фото", c_reply_ph: "Ответ клиенту — он увидит его в личном кабинете",
      c_send: "Ответить", c_send_close: "Ответить и завершить", c_close: "Завершить", c_reopen: "Вернуть в работу",
      c_assign: "Хирург", c_any_doctor: "Не назначен (видят все хирурги)", c_delete: "Удалить заявку и фото",
      c_delete_confirm: "Удалить заявку вместе со всеми фото? Это нельзя отменить.", c_log: "Журнал доступа",
      log_view: "открыл(а)", log_reply: "ответил(а)", log_status: "сменил(а) статус", log_assign: "назначил(а) хирурга",
      c_consent: "Согласие на обработку фото", c_client: "Клиент", c_secure: "Фото зашифрованы и доступны только сотрудникам клиники. Не пересылайте их в мессенджеры.",
      st_consult: "фото-заявок ждут ответа", c_status_new: "Ждёт ответа", c_status_answered: "Отвечено", c_status_closed: "Завершена",
      nav_recovery: "Восстановление", r_active: "Сейчас восстанавливаются", r_finished: "Завершённые", r_new: "Начать сопровождение",
      r_hint: "Пациент каждый день отмечает самочувствие в личном кабинете. Тревожные отметки поднимаются наверх.",
      r_patient: "Пациент", r_day: "День", r_last: "Последняя отметка", r_next: "Следующий визит", r_alert: "требует внимания",
      r_pain: "Боль", r_swelling: "Отёк", r_sw: ["нет", "слабый", "средний", "сильный"], r_no_today: "сегодня не отметился",
      r_empty: "Пока никого нет", r_phone: "Телефон пациента (личный кабинет)", r_date: "Дата операции",
      r_memo: "Памятка пациенту", r_memo_ph: "Режим, лекарства, что нельзя делать…",
      r_plan_auto: "План визитов создастся автоматически: звонок на 1-й день, снятие швов на 7-й, осмотры через 1, 3 и 6 месяцев.",
      r_start: "Начать", r_diary: "Дневник", r_plan: "План визитов", r_ms_ph: "Новый визит", r_reply_ph: "Ответ пациенту",
      r_no_entries: "Отметок пока нет", r_finish: "Завершить сопровождение", r_reopen: "Вернуть в работу",
      r_delete: "Удалить с фото", r_delete_confirm: "Удалить сопровождение вместе с дневником и фото?",
      st_recovery: "тревожных отметок после операций",
      mc_card: "Медкарта", mc_flags: "Обратить внимание", mc_no_form: "Анкета здоровья не заполнена — попросите пациента заполнить её в личном кабинете.",
      mc_no_flags: "Особых отметок нет", mc_updated: "обновлена", nav_implants: "Импланты", im_search: "Производитель, модель, серия/LOT, пациент…",
      im_hint: "Если производитель отзовёт партию — найдите её здесь и сразу увидите всех пациентов.", im_add: "Добавить имплант",
      im_kind: "Изделие", im_kind_ph: "Грудной имплант", im_manufacturer: "Производитель", im_model: "Модель", im_size: "Размер",
      im_side: "Сторона", im_side_none: "—", im_side_left: "слева", im_side_right: "справа", im_serial: "Серия / LOT",
      im_notes: "Примечание", im_date: "Дата операции", im_empty: "Имплантов не найдено", im_delete_confirm: "Удалить запись об импланте?",
      im_patient_phone: "Телефон пациента", rt_ratings: "Оценки результата", rt_month: "{m} мес.", rt_none: "Оценок пока нет",
      cmp_open: "Сравнить фото", cmp_title: "Сравнение фото", cmp_before: "Было", cmp_after: "Стало",
      ang_front: "анфас", ang_three_quarter: "¾", ang_profile_left: "профиль ←", ang_profile_right: "профиль →", ang_body: "тело",
      saved: "Сохранено", error: "Ошибка", wd: ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"],
      months: ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"],
      wd_full: ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье"],
      closed_bookings: "В этот день есть записи: {n}. Они остались активными — перенесите или отмените их.",
      ru: "рус", kk: "қаз",
    },
    kk: {
      panel_title: "Клиника панелі", login: "Логин", password: "Құпиясөз", sign_in: "Кіру", logout: "Шығу",
      open_site: "Сайт", role_admin: "Әкімші", role_surgeon: "Хирург", bad_login: "Логин немесе құпиясөз қате",
      no_access: "Бұл есептік жазбаның панельге қолжетімі жоқ",
      nav_schedule: "Кесте", nav_clients: "Клиенттер", nav_consult: "Фото-кеңестер", nav_services: "Қызметтер мен бағалар",
      nav_doctors: "Дәрігерлер", nav_users: "Қызметкерлер", nav_settings: "Баптаулар",
      st_today: "бүгінгі жазылу", st_week: "7 күндегі жазылу", st_new: "тәулікте жаңа онлайн",
      today: "Бүгін", all_doctors: "Барлық дәрігерлер", close_clinic: "Клиниканы бір күнге жабу", open_clinic: "Клиниканы ашу",
      workday: "Жұмыс күні", day_off: "Кесте бойынша демалыс", day_closed: "Күн жабық", day_opened: "Қолмен ашылған",
      clinic_closed: "Клиника жабық", no_slots: "Қабылдау жоқ", free: "Бос", closed: "Жабық", past: "Өтті",
      extra: "қос.", close_day: "Күнді жабу", open_day: "Күнді ашу (демалыс)", reset_day: "Кесте бойынша қайтару",
      add_slot: "Уақыт қосу", other_day: "Күндегі болдырылмаған және аяқталған",
      book_client: "Клиентті жазу", close_slot: "Уақытты жабу", open_slot: "Уақытты ашу", remove_slot: "Қосымша уақытты алып тастау",
      reason: "Себебі (міндетті емес)", name: "Аты", phone: "Телефон", service: "Қызмет", doctor: "Дәрігер",
      comment: "Клиент түсініктемесі", staff_note: "Клиника жазбасы (клиент көрмейді)", save: "Сақтау", cancel: "Бас тарту",
      close: "Жабу", date: "Күні", time: "Уақыты", status: "Мәртебе", source: "Көзі",
      src_online: "сайт", src_admin: "әкімші", src_assistant: "AI-көмекші",
      status_booked: "Белсенді", status_done: "Келді", status_no_show: "Келмеді", status_cancelled: "Болдырылмады",
      mark_done: "Келді", mark_no_show: "Келмеді", reschedule: "Ауыстыру", cancel_appt: "Жазылуды болдырмау",
      restore: "Қалпына келтіру", confirm_cancel: "Бұл жазылуды болдырмайсыз ба?", pick_time: "Жаңа уақытты таңдаңыз",
      no_free: "Бос уақыт жоқ", history: "Тарих", account: "Кабинеті бар", no_account: "Кабинетсіз",
      search: "Аты немесе телефон бойынша іздеу", visits: "Жазылу", last_visit: "Соңғы келу", next_visit: "Келесі",
      no_clients: "Әзірге клиенттер жоқ", consult_soon: "Фото-кеңестер 4-қадамда пайда болады: клиенттер фото жүктейді, хирург осында жауап береді.",
      consult_plan: "Сіздің тарифіңізде қолжетімсіз", add: "Қосу", edit: "Өңдеу", active: "Белсенді", hidden: "Жасырын",
      category: "Санат", title_svc: "Атауы", description: "Сипаттамасы", price_from: "Бағасы, ₸ бастап", price_to: "Бағасы, ₸ дейін (0 — «бастап»)",
      duration: "Ұзақтығы", sort: "Реті", show_on_site: "Сайтта көрсету", doctors_do: "Қай дәрігерлер жасайды",
      full_name: "Аты-жөні", position: "Лауазымы", bio: "Дәрігер туралы", experience: "Тәжірибесі, жыл", schedule: "Қабылдау кестесі",
      work_days: "Жұмыс күндері", work_from: "Басталуы", work_to: "Аяқталуы", break_from: "Үзіліс басы", break_to: "Үзіліс соңы",
      slot_len: "Уақыт ұзақтығы, мин", services_do: "Қандай қызметтер жасайды", photo: "Фото", upload_photo: "Фото жүктеу",
      doctor_active: "Жұмыс істейді (сайтта көрсету)", role: "Рөлі", linked_doctor: "Дәрігер (хирург үшін)",
      new_password: "Жаңа құпиясөз (өзгертпеу үшін бос қалдырыңыз)", user_active: "Кіруге рұқсат",
      clinic: "Клиника", texts: "Сайт мәтіндері", contacts: "Байланыс", rules: "Жазылу ережелері", plan: "Тариф",
      brand: "Атауы", tagline: "Тақырыпша", hero: "Басты тақырып", about: "Клиника туралы", address: "Мекенжай",
      hours: "Жұмыс уақыты", days_ahead: "Жазылу ашық, күн", lead: "Кемінде, мин бұрын", max_active: "Бір нөмірге белсенді жазылу",
      current_plan: "Ағымдағы тариф", per_month: "₸/ай", unlimited: "шексіз", doctors_lim: "дәрігер", staff_lim: "қызметкер",
      f_site: "Сайт", f_booking: "Онлайн жазылу", f_cabinet: "Клиент кабинеті", f_admin_panel: "Клиника панелі",
      nav_docs: "Сметалар мен келісімдер", dc_estimates: "Сметалар", dc_consents: "Келісімдер", dc_new_estimate: "Смета", dc_new_consent: "Келісім",
      dc_est_hint: "Толық смета: ота, анестезия, талдаулар, стационар, іш киім және тексерулер — пациент қорытындыны алдын ала көріп, кабинетте қабылдайды.",
      dc_con_hint: "Ақпараттандырылған келісім: пациент мәтінді кабинетте оқып, қол қояды — АЖТ және құпиясөз. Уақыты, IP және мәтін ізі сақталады.",
      dc_doc: "Құжат", dc_date: "Күні", dc_empty: "Әзірге құжат жоқ", dc_auto_items: "Позициялар автоматты толтырылады — бағаларды тексеріп, пациентке жіберіңіз.",
      dc_create: "Құру", dc_item: "Позиция", dc_qty: "Саны", dc_price: "Бағасы, ₸", dc_add_row: "Жол", dc_total: "Барлығы", dc_valid: "Жарамды мерзімі",
      dc_notes: "Пациентке ескертпе", dc_notes_ph: "Не кіреді, не бөлек төленеді, төлем шарттары…", dc_send_patient: "Пациентке жіберу",
      dc_resend: "Сақтау және жіберу", dc_print: "Басып шығару", dc_sent: "Пациент кабинетіне жіберілді", dc_delete_confirm: "Құжатты жою керек пе?",
      dc_fill_tpl: "Үлгі бойынша толтыру", dc_text: "Келісім мәтіні", dc_signed_by: "Қол қойған", dc_delete: "Жою",
      dc_legal: "Үлгі — мысал. Мәтінді заңгеріңізбен бекітіңіз. Қолтаңба: АЖТ + кабинет құпиясөзі; SMS/eGov арқылы қол қоюды кейін қосуға болады.",
      dc_st_draft: "Жоба", dc_st_sent: "Шешім күтуде", dc_st_accepted: "Қабылданды", dc_st_declined: "Сұрақ бар", dc_st_pending: "Қол күтуде", dc_st_signed: "Қол қойылды",
      f_recovery: "Қалпына келу күнделігі", f_documents: "Сметалар мен келісімдер",
      nav_waitlist: "Күту тізімі", wl_hint: "Пациенттер бос уақытты күтуде. Жазылу болдырмаса не ауыстырылса, бос уақыт оларға кабинетте автоматты ұсынылады — кім бірінші басса, сол жазылады.",
      wl_period: "Кезең", wl_offers: "Ұсынылды", wl_any: "Кез келген қызмет", wl_any_doctor: "Кез келген дәрігер", wl_booked: "Жазылды", wl_none: "әзірге бос уақыт жоқ",
      wl_empty: "Қазір ешкім күтпейді", wl_del_confirm: "Пациентті күту тізімінен шығару керек пе?", src_waitlist: "күту тізімі",
      video: "Бейне", video_open: "Бөлмені ашу", video_send: "WhatsApp-қа жіберу", video_on: "Бейнекеңес ету", video_off: "Бейнені алып тастау",
      video_wa: "Сәлеметсіз бе! Бейнекеңес сілтемесі:",
      sum_btn: "Хирургке арналған қорытынды", sum_title: "Өтінім қорытындысы", sum_ai: "AI", sum_basic: "үлгі бойынша",
      sum_note: "Қорытынды тек пациент айтқанын және сауалнама деректерін жинайды — диагнозсыз. Фото сыртқы AI-ға жіберілмейді.",
      q_dark: "қараңғы", q_bright: "тым жарық", q_blurry: "анық емес", q_small: "кішкентай",
      nav_reports: "Есептер", rep_days: "күн", rep_send_tg: "Апталық есеп Telegram-ға", rep_sent: "Есеп Telegram-ға жіберілді",
      rep_bookings: "жазылу", rep_done: "қабылдау өтті", rep_h: "сағ", rep_reply: "фото-кеңеске орташа жауап уақыты",
      rep_accepted_sum: "қабылданған сметалар сомасы", rep_funnel: "Воронка: өтінімнен отаға дейін", rep_sources: "Жазылу көздері",
      rep_f_consult: "Фото-кеңестер", rep_f_consult_answered: "Жауап берілді", rep_f_consult_booked: "Кейін жазылды",
      rep_f_estimate_sent: "Сметалар жіберілді", rep_f_estimate_accepted: "Сметалар қабылданды", rep_f_consent_signed: "Келісімге қол қойылды",
      rep_f_surgeries: "Оталар", rep_funnel_note: "Пациенттер қай қадамда жоғалатыны көрінеді.",
      rep_cancelled: "бас тартылды", rep_no_show: "келмеді", rep_waitlist: "күту тізімі: күтті / жазылды",
      rep_surgeons: "Хирургтер", rep_visits: "Қабылдау", rep_surg: "Оталар", rep_answers: "Жауаптар", rep_alerts: "Дабылдар",
      rep_rating: "Нәтиже бағасы", rep_rating_note: "Баға — отадан 1, 3 және 6 айдан кейінгі пациенттердің орташа бағасы (барлық уақыт).",
      tg_help: "Жаңа жазылулар, кеңестер, дабыл белгілері, сметалар мен қолтаңбалар туралы хабарламалар — және әр дүйсенбі 9:00-де есеп. Клиника ботын чатқа қосып, чат ID-ін осында қойыңыз.",
      tg_no_token: "Серверде TELEGRAM_BOT_TOKEN берілмеген — оны Render → Environment-ке қосыңыз.", tg_chat: "Telegram чат ID",
      tg_test: "Сақтау және тексеру", tg_ok: "Тексеру хабарламасы жіберілді",
      f_photo_consult: "Фото-кеңестер", f_ai_assistant: "AI-көмекші", f_custom_domain: "Жеке домен",
      f_analytics: "Аналитика", f_api_access: "API",
      c_all: "Барлығы", c_new: "Жауап күтуде", c_answered: "Жауап берілді", c_closed: "Аяқталған",
      c_empty: "Өтінімдер жоқ", c_photos: "фото", c_reply_ph: "Клиентке жауап — ол жеке кабинетте көреді",
      c_send: "Жауап беру", c_send_close: "Жауап беріп, аяқтау", c_close: "Аяқтау", c_reopen: "Жұмысқа қайтару",
      c_assign: "Хирург", c_any_doctor: "Тағайындалмаған (барлық хирургтер көреді)", c_delete: "Өтінім мен фотоны жою",
      c_delete_confirm: "Өтінімді барлық фотосымен жоясыз ба? Мұны қайтару мүмкін емес.", c_log: "Қолжетім журналы",
      log_view: "ашты", log_reply: "жауап берді", log_status: "мәртебені өзгертті", log_assign: "хирургті тағайындады",
      c_consent: "Фотоны өңдеуге келісім", c_client: "Клиент", c_secure: "Фотолар шифрланған және тек клиника қызметкерлеріне қолжетімді. Оларды мессенджерлерге жібермеңіз.",
      st_consult: "фото-өтінім жауап күтуде", c_status_new: "Жауап күтуде", c_status_answered: "Жауап берілді", c_status_closed: "Аяқталды",
      nav_recovery: "Қалпына келу", r_active: "Қазір қалпына келуде", r_finished: "Аяқталған", r_new: "Сүйемелдеуді бастау",
      r_hint: "Пациент күн сайын жеке кабинетте әл-ауқатын белгілейді. Алаңдатарлық белгілер жоғарыға шығады.",
      r_patient: "Пациент", r_day: "Күн", r_last: "Соңғы белгі", r_next: "Келесі келу", r_alert: "назар қажет",
      r_pain: "Ауырсыну", r_swelling: "Ісік", r_sw: ["жоқ", "әлсіз", "орташа", "қатты"], r_no_today: "бүгін белгілемеді",
      r_empty: "Әзірге ешкім жоқ", r_phone: "Пациент телефоны (жеке кабинет)", r_date: "Ота күні",
      r_memo: "Пациентке жадынама", r_memo_ph: "Тәртіп, дәрілер, не істеуге болмайды…",
      r_plan_auto: "Келу жоспары автоматты түрде жасалады: 1-күні қоңырау, 7-күні тігісті алу, 1, 3 және 6 айдан кейін тексеру.",
      r_start: "Бастау", r_diary: "Күнделік", r_plan: "Келу жоспары", r_ms_ph: "Жаңа келу", r_reply_ph: "Пациентке жауап",
      r_no_entries: "Әзірге белгілер жоқ", r_finish: "Сүйемелдеуді аяқтау", r_reopen: "Жұмысқа қайтару",
      r_delete: "Фотосымен жою", r_delete_confirm: "Сүйемелдеуді күнделігі мен фотосымен жоясыз ба?",
      st_recovery: "отадан кейінгі алаңдатарлық белгі",
      mc_card: "Медкарта", mc_flags: "Назар аудару", mc_no_form: "Денсаулық сауалнамасы толтырылмаған — пациенттен жеке кабинетте толтыруды сұраңыз.",
      mc_no_flags: "Ерекше белгілер жоқ", mc_updated: "жаңартылды", nav_implants: "Импланттар", im_search: "Өндіруші, үлгі, серия/LOT, пациент…",
      im_hint: "Өндіруші партияны кері қайтарса — осы жерден тауып, барлық пациенттерді бірден көресіз.", im_add: "Имплант қосу",
      im_kind: "Бұйым", im_kind_ph: "Кеуде импланты", im_manufacturer: "Өндіруші", im_model: "Үлгісі", im_size: "Өлшемі",
      im_side: "Жағы", im_side_none: "—", im_side_left: "сол жақ", im_side_right: "оң жақ", im_serial: "Сериясы / LOT",
      im_notes: "Ескертпе", im_date: "Ота күні", im_empty: "Импланттар табылмады", im_delete_confirm: "Имплант жазбасын жоясыз ба?",
      im_patient_phone: "Пациент телефоны", rt_ratings: "Нәтиже бағалары", rt_month: "{m} ай", rt_none: "Әзірге бағалар жоқ",
      cmp_open: "Фотоларды салыстыру", cmp_title: "Фотоларды салыстыру", cmp_before: "Болған", cmp_after: "Болды",
      ang_front: "алдынан", ang_three_quarter: "¾", ang_profile_left: "бүйірі ←", ang_profile_right: "бүйірі →", ang_body: "дене",
      saved: "Сақталды", error: "Қате", wd: ["Дс", "Сс", "Ср", "Бс", "Жм", "Сб", "Жс"],
      months: ["қаңтар", "ақпан", "наурыз", "сәуір", "мамыр", "маусым", "шілде", "тамыз", "қыркүйек", "қазан", "қараша", "желтоқсан"],
      wd_full: ["дүйсенбі", "сейсенбі", "сәрсенбі", "бейсенбі", "жұма", "сенбі", "жексенбі"],
      closed_bookings: "Бұл күні жазылулар бар: {n}. Олар белсенді қалды — ауыстырыңыз немесе болдырмаңыз.",
      ru: "рус", kk: "қаз",
    },
  };
  let lang = localStorage.getItem("admin_lang") || "ru";
  const t = k => (L[lang] && L[lang][k]) ?? L.ru[k] ?? k;

  // ---------- Помощники ----------
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmt = n => String(n || 0).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  const iso = d => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const parse = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const human = s => { const d = parse(s); return `${d.getDate()} ${t("months")[d.getMonth()]}, ${t("wd_full")[(d.getDay() + 6) % 7]}`; };
  const short = s => { const d = parse(s); return `${d.getDate()} ${t("months")[d.getMonth()]} ${d.getFullYear()}`; };
  const initials = n => n.split(" ").slice(0, 2).map(p => p[0] || "").join("");
  const fmtPhone = p => p && p.length === 12 ? `${p.slice(0, 2)} ${p.slice(2, 5)} ${p.slice(5, 8)} ${p.slice(8, 10)} ${p.slice(10)}` : p;
  const badge = st => `<span class="badge ${st}">${esc(t("status_" + st))}</span>`;

  async function api(path, opts = {}) {
    const init = { method: opts.method || "GET", headers: {}, credentials: "same-origin" };
    if (opts.form) init.body = opts.form;
    else if (opts.body !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.body); }
    const res = await fetch(path, init);
    let data = null;
    try { data = await res.json(); } catch (_) {}
    if (!res.ok) {
      const d = data && data.detail;
      let msg = d && (d.message || (typeof d === "string" ? d : null));
      if (!msg && Array.isArray(d)) msg = d.map(x => (x.loc || []).slice(-1)[0] + ": " + x.msg).join("; ");
      const e = new Error(msg || t("error")); e.status = res.status; e.code = d && d.code; throw e;
    }
    return data;
  }

  function toast(msg, err) {
    const el = document.createElement("div");
    el.className = "toast" + (err ? " err" : ""); el.textContent = msg;
    document.body.appendChild(el); setTimeout(() => el.remove(), err ? 4500 : 2200);
  }

  function modal(title, body, { wide = false, foot = "" } = {}) {
    const bg = document.createElement("div");
    bg.className = "modal-bg";
    bg.innerHTML = `<div class="modal ${wide ? "wide" : ""}" role="dialog"><div class="modal-head"><h2>${esc(title)}</h2>
      <button class="icon-btn" data-x aria-label="close">×</button></div><div class="modal-body">${body}</div>
      ${foot ? `<div class="modal-foot">${foot}</div>` : ""}</div>`;
    const close = () => { bg.remove(); document.removeEventListener("keydown", onKey); };
    const onKey = e => e.key === "Escape" && close();
    bg.addEventListener("click", e => { if (e.target === bg || e.target.closest("[data-x]")) close(); });
    document.addEventListener("keydown", onKey);
    document.body.appendChild(bg);
    return { el: bg, close };
  }

  const busy = async (btn, fn) => { btn.disabled = true; try { await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; } };

  // ---------- Состояние ----------
  const S = { me: null, view: localStorage.getItem("admin_view") || "schedule", date: null, doctorFilter: "", doctors: [], services: [] };
  const isAdmin = () => S.me && S.me.user.role === "admin";
  const docName = d => (lang === "kk" && d.name_kk) || d.name_ru;
  const svcName = s => (lang === "kk" && s.name_kk) || s.name_ru;

  const NAV = [
    ["schedule", "◷", false], ["waitlist", "⧗", false], ["clients", "☺", false], ["consult", "◩", false], ["recovery", "♡", false], ["implants", "◎", false], ["docs", "▤", false],
    ["reports", "▥", true], ["services", "₸", true], ["doctors", "✚", true], ["users", "⚿", true], ["settings", "⚙", true],
  ];

  function renderChrome() {
    document.documentElement.lang = lang;
    $$("[data-t]").forEach(el => el.textContent = t(el.dataset.t));
    $$("[data-lang-switch]").forEach(box => {
      box.innerHTML = ["ru", "kk"].map(c => `<button type="button" data-l="${c}" class="${c === lang ? "active" : ""}">${c === "ru" ? "Рус" : "Қаз"}</button>`).join("");
      box.querySelectorAll("button").forEach(b => b.onclick = () => {
        lang = b.dataset.l; localStorage.setItem("admin_lang", lang); renderChrome(); if (S.me) show(S.view);
      });
    });
    if (!S.me) return;
    $("#me-name").textContent = S.me.user.name;
    $("#me-role").textContent = t("role_" + S.me.user.role);
    $("#nav").innerHTML = NAV.filter(([, , adm]) => !adm || isAdmin()).map(([k, ico]) =>
      `<button data-v="${k}" class="${k === S.view ? "active" : ""}"><span class="ico">${ico}</span>${esc(t("nav_" + k))}${k === "consult" && S.me.stats && S.me.stats.consult_new ? `<span class="nav-count">${S.me.stats.consult_new}</span>` : ""}${k === "recovery" && S.me.stats && S.me.stats.recovery_alerts ? `<span class="nav-count alert">${S.me.stats.recovery_alerts}</span>` : ""}</button>`).join("");
    $$("#nav button").forEach(b => b.onclick = () => show(b.dataset.v));
  }

  async function loadRefs() {
    [S.doctors, S.services] = await Promise.all([api("/api/admin/doctors"), api("/api/admin/services")]);
  }

  async function show(view) {
    if (!NAV.some(([k, , adm]) => k === view && (!adm || isAdmin()))) view = "schedule";
    S.view = view; localStorage.setItem("admin_view", view);
    renderChrome();
    $("#title").textContent = t("nav_" + view);
    $("#view").innerHTML = `<p class="muted">…</p>`;
    try { await VIEWS[view](); } catch (e) {
      if (e.status === 401) return showLogin();
      $("#view").innerHTML = `<p class="error">${esc(e.message)}</p>`;
    }
  }

  // ---------- Расписание ----------
  async function viewSchedule() {
    S.me = await api("/api/admin/me");
    if (!S.date) S.date = S.me.clinic.today;
    await loadRefs();
    const isSurgeon = !isAdmin();
    const q = new URLSearchParams({ date: S.date, lang });
    if (S.doctorFilter && !isSurgeon) q.set("doctor_id", S.doctorFilter);
    const data = await api("/api/admin/schedule?" + q);
    const st = S.me.stats;
    const clinicClosed = data.doctors.some(c => c.day.closed && c.day.closed.clinic);

    let html = `<div class="stats"><div class="stat"><b>${st.today}</b><span>${esc(t("st_today"))}</span></div>
      <div class="stat"><b>${st.week}</b><span>${esc(t("st_week"))}</span></div>
      <div class="stat"><b>${st.new_online}</b><span>${esc(t("st_new"))}</span></div>
      ${S.me.clinic.features.includes("photo_consult") ? `<div class="stat click" data-goconsult><b>${st.consult_new}</b><span>${esc(t("st_consult"))}</span></div>` : ""}
      ${S.me.clinic.features.includes("recovery") ? `<div class="stat click ${st.recovery_alerts ? "alert" : ""}" data-gorecovery><b>${st.recovery_alerts}</b><span>${esc(t("st_recovery"))}</span></div>` : ""}</div>
      <div class="toolbar">
        <button class="icon-btn" data-shift="-1" aria-label="prev">‹</button>
        <div class="date-label">${esc(human(S.date))}</div>
        <button class="icon-btn" data-shift="1" aria-label="next">›</button>
        <button class="btn ghost sm" data-today>${esc(t("today"))}</button>
        <input type="date" class="input" style="width:auto" value="${S.date}" data-pick>
        ${isSurgeon ? "" : `<select class="input" style="width:auto" data-filter>
          <option value="">${esc(t("all_doctors"))}</option>
          ${S.doctors.filter(d => d.active).map(d => `<option value="${d.id}" ${String(d.id) === String(S.doctorFilter) ? "selected" : ""}>${esc(docName(d))}</option>`).join("")}
        </select>
        <button class="btn ghost sm" data-clinic style="margin-left:auto">${esc(clinicClosed ? t("open_clinic") : t("close_clinic"))}</button>`}
      </div><div class="cols">`;

    for (const col of data.doctors) {
      const d = col.day;
      const state = d.closed ? (d.closed.clinic ? t("clinic_closed") : t("day_closed")) + (d.closed.reason ? ` · ${d.closed.reason}` : "")
        : d.opened ? t("day_opened") : d.is_workday ? `${t("workday")} · ${col.doctor.work_start}–${col.doctor.work_end}` : t("day_off");
      html += `<div class="col"><div class="col-head"><div><h3>${esc(col.doctor.name)}</h3>
        <div class="day-state ${d.closed ? "muted" : ""}">${esc(state)}</div></div>
        <div class="menu"><button class="icon-btn" data-menu="${col.doctor.id}">⋯</button>
        <div class="menu-list" hidden data-menu-list="${col.doctor.id}">
          ${d.closed && !d.closed.clinic || d.opened ? `<button data-day="reset" data-doc="${col.doctor.id}">${esc(t("reset_day"))}</button>` : ""}
          ${!d.closed ? `<button data-day="close" data-doc="${col.doctor.id}">${esc(t("close_day"))}</button>` : ""}
          ${!d.is_workday && !d.opened ? `<button data-day="open" data-doc="${col.doctor.id}">${esc(t("open_day"))}</button>` : ""}
          <button data-addslot="${col.doctor.id}">${esc(t("add_slot"))}</button>
        </div></div></div><div class="slots">`;
      if (!col.slots.length) html += `<div class="empty-day">${esc(t("no_slots"))}</div>`;
      for (const s of col.slots) {
        const a = s.appointment;
        const ex = s.extra ? `<span class="extra">${esc(t("extra"))}</span>` : "";
        if (a) html += `<button class="s booked" data-appt="${a.id}"><span class="tm">${s.time}</span>
            <span style="min-width:0"><div class="who">${a.video_url ? "🎥 " : ""}${esc(a.name)}${ex}</div><div class="what">${esc(a.service || "")} · ${esc(fmtPhone(a.phone))}</div></span></button>`;
        else html += `<button class="s ${s.status}" data-slot="${s.time}" data-doc="${col.doctor.id}" data-st="${s.status}" data-extra="${s.extra ? 1 : ""}">
            <span class="tm">${s.time}</span><span>${esc(t(s.status))}${s.reason ? " · " + esc(s.reason) : ""}${ex}</span></button>`;
      }
      html += `</div></div>`;
    }
    html += `</div>`;
    if (data.other.length) {
      html += `<h3 style="margin:26px 0 10px">${esc(t("other_day"))}</h3><table class="table responsive"><tbody>` +
        data.other.map(a => `<tr class="click" data-other="${a.id}"><td>${a.time}</td><td><b>${esc(a.name)}</b><br><span class="muted small">${esc(fmtPhone(a.phone))}</span></td>
          <td>${esc(a.service || "")}<br><span class="muted small">${esc(docName(S.doctors.find(d => d.id === a.doctor_id) || { name_ru: "" }))}</span></td><td>${badge(a.status)}</td></tr>`).join("") +
        `</tbody></table>`;
    }
    $("#view").innerHTML = html;

    const v = $("#view");
    $$("[data-shift]", v).forEach(b => b.onclick = () => { const d = parse(S.date); d.setDate(d.getDate() + Number(b.dataset.shift)); S.date = iso(d); show("schedule"); });
    $("[data-today]", v).onclick = () => { S.date = S.me.clinic.today; show("schedule"); };
    const gc = $("[data-goconsult]", v); if (gc) gc.onclick = () => show("consult");
    const gr = $("[data-gorecovery]", v); if (gr) gr.onclick = () => show("recovery");
    $("[data-pick]", v).onchange = e => { if (e.target.value) { S.date = e.target.value; show("schedule"); } };
    const f = $("[data-filter]", v); if (f) f.onchange = () => { S.doctorFilter = f.value; show("schedule"); };
    const cb = $("[data-clinic]", v);
    if (cb) cb.onclick = () => clinicDay(clinicClosed);
    $$("[data-menu]", v).forEach(b => b.onclick = e => {
      e.stopPropagation();
      const list = $(`[data-menu-list="${b.dataset.menu}"]`, v), was = list.hidden;
      $$(".menu-list", v).forEach(x => x.hidden = true); list.hidden = !was;
    });
    document.onclick = () => $$(".menu-list").forEach(x => x.hidden = true);
    $$("[data-day]", v).forEach(b => b.onclick = () => dayAction(Number(b.dataset.doc), b.dataset.day));
    $$("[data-addslot]", v).forEach(b => b.onclick = () => addSlot(Number(b.dataset.addslot)));
    const all = [...data.doctors.flatMap(c => c.slots.filter(s => s.appointment).map(s => s.appointment)), ...data.other];
    $$("[data-appt], [data-other]", v).forEach(b => b.onclick = () => apptModal(all.find(a => a.id === Number(b.dataset.appt || b.dataset.other))));
    $$("[data-slot]", v).forEach(b => b.onclick = () => slotModal(Number(b.dataset.doc), b.dataset.slot, b.dataset.st, !!b.dataset.extra));
  }

  async function changeSlot(body) {
    const r = await api("/api/admin/slots", { method: "POST", body });
    if (r.bookings_on_day) alert(t("closed_bookings").replace("{n}", r.bookings_on_day));
    toast(t("saved")); show("schedule");
  }

  function dayAction(docId, action) {
    if (action !== "close") return changeSlot({ doctor_id: docId, date: S.date, time: null, action }).catch(e => toast(e.message, true));
    const m = modal(t("close_day"), `<label class="field"><span>${esc(t("reason"))}</span><input data-r maxlength="200"></label>`,
      { foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn red" data-ok>${esc(t("close_day"))}</button>` });
    $("[data-ok]", m.el).onclick = e => busy(e.target, async () => { await changeSlot({ doctor_id: docId, date: S.date, time: null, action: "close", reason: $("[data-r]", m.el).value }); m.close(); });
  }

  function clinicDay(isClosed) {
    if (isClosed) return changeSlot({ doctor_id: null, date: S.date, time: null, action: "reset" }).catch(e => toast(e.message, true));
    const m = modal(t("close_clinic"), `<p class="muted">${esc(human(S.date))}</p><label class="field"><span>${esc(t("reason"))}</span><input data-r maxlength="200"></label>`,
      { foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn red" data-ok>${esc(t("close_clinic"))}</button>` });
    $("[data-ok]", m.el).onclick = e => busy(e.target, async () => { await changeSlot({ doctor_id: null, date: S.date, time: null, action: "close", reason: $("[data-r]", m.el).value }); m.close(); });
  }

  function addSlot(docId) {
    const m = modal(t("add_slot"), `<label class="field"><span>${esc(t("time"))}</span><input type="time" data-tm value="19:00" step="300"></label>`,
      { foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn" data-ok>${esc(t("add"))}</button>` });
    $("[data-ok]", m.el).onclick = e => busy(e.target, async () => { await changeSlot({ doctor_id: docId, date: S.date, time: $("[data-tm]", m.el).value, action: "open" }); m.close(); });
  }

  function slotModal(docId, time, status, extra) {
    const doc = S.doctors.find(d => d.id === docId);
    const title = `${human(S.date)}, ${time}`;
    if (status === "closed") {
      const m = modal(title, `<p>${esc(docName(doc))}</p>`, { foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn green" data-open>${esc(t("open_slot"))}</button>` });
      $("[data-open]", m.el).onclick = e => busy(e.target, async () => { await changeSlot({ doctor_id: docId, date: S.date, time, action: "reset" }); m.close(); });
      return;
    }
    if (status === "past") return;
    const svc = S.services.filter(s => s.active && s.doctor_ids.includes(docId));
    const m = modal(title, `<p class="muted" style="margin-top:0">${esc(docName(doc))}</p>
      <form class="stack" data-f>
        <div class="grid2"><label class="field"><span>${esc(t("name"))}</span><input name="name" required minlength="2"></label>
        <label class="field"><span>${esc(t("phone"))}</span><input name="phone" type="tel" placeholder="+7 7XX XXX XX XX" required></label></div>
        <label class="field"><span>${esc(t("service"))}</span><select name="service_id"><option value="">—</option>
          ${svc.map(s => `<option value="${s.id}">${esc(svcName(s))}</option>`).join("")}</select></label>
        <label class="field"><span>${esc(t("comment"))}</span><textarea name="comment" rows="2"></textarea></label>
        <div class="error" data-err></div>
      </form>`, { foot: `<button class="btn ghost" data-close-slot>${esc(extra ? t("remove_slot") : t("close_slot"))}</button>
        <button class="btn" data-book>${esc(t("book_client"))}</button>` });
    $("[data-close-slot]", m.el).onclick = e => busy(e.target, async () => {
      await changeSlot({ doctor_id: docId, date: S.date, time, action: extra ? "reset" : "close" }); m.close(); });
    $("[data-book]", m.el).onclick = e => busy(e.target, async () => {
      const f = $("[data-f]", m.el);
      if (!f.reportValidity()) return;
      try {
        await api("/api/admin/appointments", { method: "POST", body: { doctor_id: docId, date: S.date, time,
          name: f.name.value, phone: f.phone.value, comment: f.comment.value, service_id: f.service_id.value ? Number(f.service_id.value) : null } });
      } catch (ex) { $("[data-err]", m.el).textContent = ex.message; return; }
      m.close(); toast(t("saved")); show("schedule");
    });
  }

  function apptModal(a) {
    const doc = S.doctors.find(d => d.id === a.doctor_id);
    const m = modal(`${a.time} · ${a.name}`, `
      <dl class="kv"><dt>${esc(t("date"))}</dt><dd>${esc(human(a.date))}, ${a.time}</dd>
        <dt>${esc(t("doctor"))}</dt><dd>${esc(doc ? docName(doc) : a.doctor)}</dd>
        <dt>${esc(t("service"))}</dt><dd>${esc(a.service || "—")}</dd>
        <dt>${esc(t("phone"))}</dt><dd><a href="tel:${esc(a.phone)}">${esc(fmtPhone(a.phone))}</a> ·
          <a href="https://wa.me/${esc(a.phone.replace("+", ""))}" target="_blank" rel="noopener">WhatsApp</a></dd>
        <dt>${esc(t("status"))}</dt><dd>${badge(a.status)} <span class="badge src">${esc(t("src_" + a.source))}</span>
          <span class="badge">${esc(a.has_account ? t("account") : t("no_account"))}</span></dd>
        ${a.comment ? `<dt>${esc(t("comment"))}</dt><dd>${esc(a.comment)}</dd>` : ""}
        <dt>${esc(t("video"))}</dt><dd>${a.video_url ? `<a href="${esc(a.video_url)}" target="_blank" rel="noopener">🎥 ${esc(t("video_open"))}</a>
          · <a href="https://wa.me/${esc(a.phone.replace("+", ""))}?text=${encodeURIComponent(t("video_wa") + " " + a.video_url)}" target="_blank" rel="noopener">${esc(t("video_send"))}</a> · ` : ""}
          ${a.status === "booked" ? `<button class="btn-link small" data-video="${a.video_url ? 0 : 1}">${esc(t(a.video_url ? "video_off" : "video_on"))}</button>` : (a.video_url ? "" : "—")}</dd></dl>
      <label class="field"><span>${esc(t("staff_note"))}</span><textarea rows="2" data-note>${esc(a.staff_note || "")}</textarea></label>
      <div class="row" style="margin-top:8px"><button class="btn ghost sm" data-save-note>${esc(t("save"))}</button>
        <button class="btn ghost sm" data-hist>${esc(t("history"))}</button></div>
      <div data-move hidden style="margin-top:18px"></div>`, {
      foot: a.status === "booked"
        ? `<button class="btn red" data-st="cancelled">${esc(t("cancel_appt"))}</button><button class="btn ghost" data-resched>${esc(t("reschedule"))}</button>
           <button class="btn ghost" data-st="no_show">${esc(t("mark_no_show"))}</button><button class="btn green" data-st="done">${esc(t("mark_done"))}</button>`
        : `<button class="btn ghost" data-st="booked">${esc(t("restore"))}</button>` });
    $("[data-save-note]", m.el).onclick = e => busy(e.target, async () => {
      await api(`/api/admin/appointments/${a.id}/note`, { method: "POST", body: { staff_note: $("[data-note]", m.el).value } });
      a.staff_note = $("[data-note]", m.el).value; toast(t("saved")); });
    $("[data-hist]", m.el).onclick = () => { m.close(); clientModal(a.phone); };
    const vb = $("[data-video]", m.el);
    if (vb) vb.onclick = () => busy(vb, async () => {
      const na = await api(`/api/admin/appointments/${a.id}/video`, { method: "POST", body: { on: vb.dataset.video === "1" } });
      m.close(); apptModal({ ...a, video_url: na.video_url });
    });
    $$("[data-st]", m.el).forEach(b => b.onclick = () => busy(b, async () => {
      if (b.dataset.st === "cancelled" && !confirm(t("confirm_cancel"))) return;
      await api(`/api/admin/appointments/${a.id}/status`, { method: "POST", body: { status: b.dataset.st } });
      m.close(); toast(t("saved")); if (S.view === "schedule") show("schedule");
    }));
    const rs = $("[data-resched]", m.el);
    if (rs) rs.onclick = () => moveForm(a, m);
  }

  function moveForm(a, m) {
    const box = $("[data-move]", m.el); box.hidden = false;
    const docs = isAdmin() ? S.doctors.filter(d => d.active) : S.doctors.filter(d => d.id === S.me.user.doctor_id);
    box.innerHTML = `<div class="section-title">${esc(t("reschedule"))}</div><div class="grid2" style="margin-top:12px">
      <label class="field"><span>${esc(t("doctor"))}</span><select data-md>${docs.map(d => `<option value="${d.id}" ${d.id === a.doctor_id ? "selected" : ""}>${esc(docName(d))}</option>`).join("")}</select></label>
      <label class="field"><span>${esc(t("date"))}</span><input type="date" data-mdate value="${a.date}"></label></div>
      <div class="subhead small muted" style="margin:12px 0 6px">${esc(t("pick_time"))}</div><div class="times" data-mt></div>`;
    const load = async () => {
      const times = await api(`/api/admin/free-slots?doctor_id=${$("[data-md]", box).value}&date=${$("[data-mdate]", box).value}`);
      $("[data-mt]", box).innerHTML = times.length ? times.map(x => `<button type="button" data-tm="${x}">${x}</button>`).join("") : `<span class="muted">${esc(t("no_free"))}</span>`;
      $$("[data-tm]", box).forEach(b => b.onclick = () => busy(b, async () => {
        await api(`/api/admin/appointments/${a.id}/reschedule`, { method: "POST",
          body: { date: $("[data-mdate]", box).value, time: b.dataset.tm, doctor_id: Number($("[data-md]", box).value) } });
        m.close(); toast(t("saved")); show("schedule");
      }));
    };
    $("[data-md]", box).onchange = load; $("[data-mdate]", box).onchange = load;
    load().catch(e => toast(e.message, true));
    box.scrollIntoView({ behavior: "smooth" });
  }

  // ---------- Клиенты ----------
  async function viewClients() {
    if (!S.doctors.length) await loadRefs();
    $("#view").innerHTML = `<div class="toolbar"><input class="input" style="max-width:380px" placeholder="${esc(t("search"))}" data-q></div><div data-list></div>`;
    let timer;
    const load = async () => {
      const rows = await api(`/api/admin/clients?lang=${lang}&q=${encodeURIComponent($("[data-q]").value)}`);
      $("[data-list]").innerHTML = rows.length ? `<table class="table responsive"><thead><tr><th>${esc(t("name"))}</th><th>${esc(t("phone"))}</th>
        <th>${esc(t("visits"))}</th><th>${esc(t("last_visit"))}</th><th>${esc(t("next_visit"))}</th><th></th></tr></thead><tbody>` +
        rows.map(r => `<tr class="click" data-ph="${esc(r.phone)}"><td><b>${esc(r.name)}</b></td><td>${esc(fmtPhone(r.phone))}</td>
          <td>${r.total}${r.no_show ? ` <span class="badge no_show">${r.no_show} ✕</span>` : ""}</td>
          <td>${r.last_visit ? esc(short(r.last_visit)) : "—"}</td><td>${r.next_visit ? esc(short(r.next_visit)) : "—"}</td>
          <td>${r.has_account ? `<span class="badge booked">${esc(t("account"))}</span>` : ""}</td></tr>`).join("") + `</tbody></table>`
        : `<p class="muted">${esc(t("no_clients"))}</p>`;
      $$("[data-ph]").forEach(tr => tr.onclick = () => clientModal(tr.dataset.ph));
    };
    $("[data-q]").oninput = () => { clearTimeout(timer); timer = setTimeout(() => load().catch(e => toast(e.message, true)), 250); };
    await load();
  }

  async function clientModal(phone) {
    const h = await api(`/api/admin/clients/history?lang=${lang}&phone=${encodeURIComponent(phone)}`);
    const m = modal(h.name, `<dl class="kv"><dt>${esc(t("phone"))}</dt><dd><a href="tel:${esc(h.phone)}">${esc(fmtPhone(h.phone))}</a> ·
        <a href="https://wa.me/${esc(h.phone.replace("+", ""))}" target="_blank" rel="noopener">WhatsApp</a></dd>
        <dt>${esc(t("visits"))}</dt><dd>${h.appointments.length} · ${esc(h.account ? t("account") : t("no_account"))}</dd></dl>
      <div class="section-title">${esc(t("history"))}</div><div class="hist" style="margin-top:12px">` +
      h.appointments.map(a => `<div class="h" data-a="${a.id}" style="cursor:pointer"><div><b>${esc(short(a.date))}</b><br><span class="muted small">${a.time}</span></div>
        <div><div>${esc(a.service || "—")}</div><div class="muted small">${esc(a.doctor)}${a.staff_note ? " · ✎ " + esc(a.staff_note) : ""}</div></div>
        <div>${badge(a.status)}</div></div>`).join("") + `</div>`, { wide: true });
    if (h.account) medcardInto(m.el.querySelector(".modal-body"), h.phone, "afterbegin");
    $$("[data-a]", m.el).forEach(el => el.onclick = () => { m.close(); apptModal(h.appointments.find(a => a.id === Number(el.dataset.a))); });
  }

  // ---------- Фото-консультации ----------
  const stamp = v => { const d = new Date(v.replace(" ", "T") + "Z"); return `${d.getDate()} ${t("months")[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
  const cBadge = st => `<span class="badge c-${st}">${esc(t("c_status_" + st))}</span>`;
  const nl2br = s => esc(s).replace(/\n/g, "<br>");

  async function viewConsult() {
    if (!S.me.clinic.features.includes("photo_consult")) {
      $("#view").innerHTML = `<div class="card placeholder"><div class="big">◩</div><p>${esc(t("consult_plan"))}</p></div>`;
      return;
    }
    if (!S.doctors.length) await loadRefs();
    S.cFilter = S.cFilter ?? "new";
    const rows = await api(`/api/admin/consultations?lang=${lang}&status=${S.cFilter}`);
    $("#view").innerHTML = `<div class="toolbar">${["new", "answered", "closed", ""].map(f =>
        `<button class="btn ${f === S.cFilter ? "" : "ghost"} sm" data-cf="${f}">${esc(t(f ? "c_" + f : "c_all"))}</button>`).join("")}</div>
      ${rows.length ? `<div class="c-list">${rows.map(r => `<button class="c-card" data-c="${r.id}">
        <div class="c-cover">${r.cover ? `<img loading="lazy" alt="" src="/api/consult-photos/${r.cover}?thumb=1">` : ""}<span>${r.photos} ${esc(t("c_photos"))}</span></div>
        <div class="c-body"><div class="c-top"><b>${esc(r.name)}</b>${cBadge(r.status)}</div>
          <div class="muted small">${esc(stamp(r.created_at))}${r.service ? " · " + esc(r.service) : ""}${r.doctor ? " · " + esc(r.doctor) : ""}</div>
          <p>${esc(r.preview)}</p></div></button>`).join("")}</div>` : `<p class="muted">${esc(t("c_empty"))}</p>`}`;
    $$("[data-cf]").forEach(b => b.onclick = () => { S.cFilter = b.dataset.cf; show("consult"); });
    $$("[data-c]").forEach(b => b.onclick = () => consultModal(Number(b.dataset.c)).catch(e => toast(e.message, true)));
  }

  async function consultModal(id) {
    const c = await api(`/api/admin/consultations/${id}?lang=${lang}`);
    const docOpts = `<option value="">${esc(t("c_any_doctor"))}</option>` + S.doctors.filter(d => d.active).map(d =>
      `<option value="${d.id}" ${d.id === c.doctor_id ? "selected" : ""}>${esc(docName(d))}</option>`).join("");
    const body = `<div class="c-detail">
      <div class="c-photos">${c.photos.map(p => `<a href="/api/consult-photos/${p.id}" target="_blank" rel="noopener" class="c-ph"><img alt="" src="/api/consult-photos/${p.id}?thumb=1">${p.quality && p.quality.length ? `<span class="c-q">⚠ ${esc(p.quality.map(q => t("q_" + q)).join(", "))}</span>` : ""}</a>`).join("")}
        <p class="muted small">🔒 ${esc(t("c_secure"))}</p></div>
      <div>
        <dl class="kv"><dt>${esc(t("c_client"))}</dt><dd><b>${esc(c.name)}</b><br><a href="tel:${esc(c.phone)}">${esc(fmtPhone(c.phone))}</a> ·
          <a href="https://wa.me/${esc(c.phone.replace("+", ""))}" target="_blank" rel="noopener">WhatsApp</a></dd>
          <dt>${esc(t("status"))}</dt><dd>${cBadge(c.status)}</dd>
          ${c.service ? `<dt>${esc(t("service"))}</dt><dd>${esc(c.service)}</dd>` : ""}
          <dt>${esc(t("c_assign"))}</dt><dd>${isAdmin() ? `<select class="input" data-assign>${docOpts}</select>` : esc(c.doctor || t("c_any_doctor"))}</dd>
          <dt>${esc(t("c_consent"))}</dt><dd>${esc(stamp(c.consent_at))}</dd></dl>
        <div class="c-sum" data-sumbox><button class="btn ghost sm" data-sum>✦ ${esc(t("sum_btn"))}</button></div>
        <div class="c-thread">${c.messages.map(m => `<div class="c-msg ${m.author}"><div class="who">${esc(m.author_name)} · ${esc(stamp(m.created_at))}</div>${nl2br(m.text)}</div>`).join("")}</div>
        <textarea class="input" rows="4" data-text placeholder="${esc(t("c_reply_ph"))}"></textarea>
        <div class="row" style="margin-top:10px;gap:8px;flex-wrap:wrap">
          <button class="btn sm" data-send>${esc(t("c_send"))}</button>
          <button class="btn ghost sm" data-send-close>${esc(t("c_send_close"))}</button>
          <button class="btn ghost sm" data-toggle>${esc(t(c.status === "closed" ? "c_reopen" : "c_close"))}</button>
          ${isAdmin() ? `<button class="btn ghost sm danger" data-del style="margin-left:auto">${esc(t("c_delete"))}</button>` : ""}
        </div>
        <details class="c-log"><summary>${esc(t("c_log"))}</summary>${c.log.map(l => `<div class="small muted">${esc(stamp(l.at))} — ${esc(l.user_name)} ${esc(t("log_" + l.action))}</div>`).join("")}</details>
      </div></div>`;
    const m = modal(c.name, body, { wide: true });
    medcardInto($(".c-detail > div:last-child", m.el), c.phone, "afterbegin", true);
    const done = async () => { m.close(); S.me = await api("/api/admin/me"); show("consult"); };
    const send = close => e => busy(e.target, async () => {
      const text = $("[data-text]", m.el).value.trim();
      if (!text) return;
      await api(`/api/admin/consultations/${id}/reply`, { method: "POST", body: { text, close } });
      toast(t("saved")); await done();
    });
    $("[data-sum]", m.el).onclick = e => busy(e.target, async () => {
      const r = await api(`/api/admin/consultations/${id}/summary`);
      $("[data-sumbox]", m.el).innerHTML = `<div class="c-sum-card"><div class="c-sum-head">${esc(t("sum_title"))}
        <span class="badge">${esc(t(r.mode === "ai" ? "sum_ai" : "sum_basic"))}</span></div>
        <div class="c-sum-text">${nl2br(r.text)}</div><p class="muted small" style="margin:8px 0 0">${esc(t("sum_note"))}</p></div>`;
    });
    $("[data-send]", m.el).onclick = send(false);
    $("[data-send-close]", m.el).onclick = send(true);
    $("[data-toggle]", m.el).onclick = e => busy(e.target, async () => {
      await api(`/api/admin/consultations/${id}/status`, { method: "POST", body: { status: c.status === "closed" ? "new" : "closed" } });
      await done();
    });
    const as = $("[data-assign]", m.el);
    if (as) as.onchange = () => api(`/api/admin/consultations/${id}/assign`, { method: "POST", body: { doctor_id: as.value ? Number(as.value) : null } })
      .then(() => toast(t("saved"))).catch(e => toast(e.message, true));
    const del = $("[data-del]", m.el);
    if (del) del.onclick = e => { if (confirm(t("c_delete_confirm"))) busy(e.target, async () => {
      await api(`/api/admin/consultations/${id}`, { method: "DELETE" }); await done(); }); };
  }

  // ---------- Восстановление после операций ----------
  const painCls = p => p >= 7 ? "cancelled" : p >= 4 ? "c-new" : "booked";

  async function viewRecovery() {
    if (!S.me.clinic.features.includes("recovery")) {
      $("#view").innerHTML = `<div class="card placeholder"><div class="big">♡</div><p>${esc(t("consult_plan"))}</p></div>`;
      return;
    }
    if (!S.doctors.length) await loadRefs();
    S.rFilter = S.rFilter || "active";
    const rows = await api(`/api/admin/recoveries?lang=${lang}&status=${S.rFilter}`);
    $("#view").innerHTML = `<div class="toolbar">
        ${["active", "finished"].map(f => `<button class="btn ${f === S.rFilter ? "" : "ghost"} sm" data-rf="${f}">${esc(t("r_" + f))}</button>`).join("")}
        <button class="btn sm" data-new style="margin-left:auto">+ ${esc(t("r_new"))}</button></div>
      <p class="muted small" style="margin-top:0">${esc(t("r_hint"))}</p>
      ${rows.length ? `<table class="table responsive"><thead><tr><th>${esc(t("r_patient"))}</th><th>${esc(t("r_day"))}</th>
        <th>${esc(t("service"))}</th><th>${esc(t("r_last"))}</th><th>${esc(t("r_next"))}</th></tr></thead><tbody>` +
        rows.map(r => `<tr class="click${r.alerts ? " r-alert" : ""}" data-r="${r.id}">
          <td><b>${esc(r.client_name)}</b><br><span class="muted small">${esc(fmtPhone(r.client_phone))}</span></td>
          <td>${r.day_n >= 0 ? r.day_n : "—"}</td>
          <td>${esc(r.service || "—")}<br><span class="muted small">${esc(r.doctor)}</span></td>
          <td>${r.alerts ? `<span class="badge cancelled">⚠ ${esc(t("r_alert"))}</span> ` : ""}
            ${r.last_pain !== null ? `<span class="badge ${painCls(r.last_pain)}">${esc(t("r_pain"))} ${r.last_pain}/10</span>` : ""}
            ${r.no_checkin_today && S.rFilter === "active" ? `<br><span class="muted small">${esc(t("r_no_today"))}</span>` : ""}</td>
          <td>${r.next_due ? esc(short(r.next_due)) : "—"}</td></tr>`).join("") + `</tbody></table>`
        : `<p class="muted">${esc(t("r_empty"))}</p>`}`;
    $$("[data-rf]").forEach(b => b.onclick = () => { S.rFilter = b.dataset.rf; show("recovery"); });
    $$("[data-r]").forEach(tr => tr.onclick = () => recoveryModal(Number(tr.dataset.r)).catch(e => toast(e.message, true)));
    $("[data-new]").onclick = newRecovery;
  }

  function newRecovery() {
    const today = S.me.clinic.today;
    const m = modal(t("r_new"), `<form class="stack" data-f>
      <label class="field"><span>${esc(t("r_phone"))}</span><input name="phone" type="tel" required placeholder="+7 7XX XXX XX XX"></label>
      ${isAdmin() ? `<label class="field"><span>${esc(t("doctor"))}</span><select name="doctor_id">${S.doctors.filter(d => d.active).map(d => `<option value="${d.id}">${esc(docName(d))}</option>`).join("")}</select></label>` : ""}
      <label class="field"><span>${esc(t("service"))}</span><select name="service_id"><option value="">—</option>${S.services.filter(s => s.active).map(s => `<option value="${s.id}">${esc(svcName(s))}</option>`).join("")}</select></label>
      <label class="field"><span>${esc(t("r_date"))}</span><input name="surgery_date" type="date" value="${today}" required></label>
      <label class="field"><span>${esc(t("r_memo"))}</span><textarea name="instructions" rows="5" placeholder="${esc(t("r_memo_ph"))}"></textarea></label>
      <p class="muted small" style="margin:0">${esc(t("r_plan_auto"))}</p>
      <div class="error" data-err></div>
      <button class="btn" type="submit">${esc(t("r_start"))}</button></form>`);
    $("[data-f]", m.el).onsubmit = e => {
      e.preventDefault();
      const f = e.target;
      busy(f.querySelector("[type=submit]"), async () => {
        try {
          const res = await api("/api/admin/recoveries", { method: "POST", body: {
            phone: f.phone.value, doctor_id: f.doctor_id ? Number(f.doctor_id.value) : null,
            service_id: f.service_id.value ? Number(f.service_id.value) : null,
            surgery_date: f.surgery_date.value, instructions: f.instructions.value } });
          m.close(); S.rFilter = "active"; await show("recovery"); recoveryModal(res.id);
        } catch (ex) { $("[data-err]", m.el).textContent = ex.message; }
      });
    };
  }

  const rPhotos = r => { const out = []; [...r.checkins].reverse().forEach(c => (c.photo_items || []).forEach(p => out.push({ ...p, day: c.day }))); return out; };

  async function recoveryModal(id) {
    const r = await api(`/api/admin/recoveries/${id}?lang=${lang}`);
    const sw = t("r_sw");
    const entries = r.checkins.map(c => `<div class="r-entry${c.alert ? " alert" : ""}">
      <div class="row" style="gap:6px"><b>${esc(short(c.day))}</b>
        <span class="badge ${painCls(c.pain)}">${esc(t("r_pain"))} ${c.pain}/10</span>
        <span class="badge">${esc(t("r_swelling"))}: ${esc(sw[c.swelling])}</span>
        ${c.temperature ? `<span class="badge ${c.temperature >= 38 ? "cancelled" : ""}">${c.temperature} °C</span>` : ""}</div>
      ${c.flag_labels.length ? `<div class="r-flags">⚠ ${c.flag_labels.map(esc).join("; ")}</div>` : ""}
      ${c.note ? `<div>${nl2br(c.note)}</div>` : ""}
      ${c.photos.length ? `<div class="r-photos">${c.photos.map(p => `<a href="/api/recovery-photos/${p}" target="_blank" rel="noopener"><img alt="" src="/api/recovery-photos/${p}?thumb=1"></a>`).join("")}</div>` : ""}
      ${c.reply ? `<div class="c-msg staff"><div class="who">${esc(c.reply_by)}</div>${nl2br(c.reply)}</div>`
        : `<form class="row" data-reply="${c.id}" style="gap:8px"><input class="input" style="flex:1;min-width:200px" placeholder="${esc(t("r_reply_ph"))}" required>
           <button class="btn sm" type="submit">${esc(t("c_send"))}</button></form>`}
    </div>`).join("") || `<p class="muted">${esc(t("r_no_entries"))}</p>`;
    const body = `<dl class="kv"><dt>${esc(t("r_patient"))}</dt><dd><b>${esc(r.client_name)}</b> · <a href="tel:${esc(r.client_phone)}">${esc(fmtPhone(r.client_phone))}</a> ·
        <a href="https://wa.me/${esc(r.client_phone.replace("+", ""))}" target="_blank" rel="noopener">WhatsApp</a></dd>
      <dt>${esc(t("r_date"))}</dt><dd>${esc(short(r.surgery_date))} · ${esc(t("r_day"))} ${r.day_n}</dd>
      <dt>${esc(t("service"))}</dt><dd>${esc(r.service || "—")} · ${esc(r.doctor || "")}</dd></dl>
      <div class="r-cols"><div><div class="row" style="justify-content:space-between"><div class="section-title">${esc(t("r_diary"))}</div>
        ${rPhotos(r).length > 1 ? `<button class="btn ghost sm" data-compare>⇆ ${esc(t("cmp_open"))}</button>` : ""}</div>${entries}</div>
      <div>
        <div class="section-title">${esc(t("r_memo"))}</div>
        <textarea class="input" rows="5" data-memo>${esc(r.instructions)}</textarea>
        <button class="btn ghost sm" data-save-memo style="margin-top:8px">${esc(t("save"))}</button>
        <div class="section-title" style="margin-top:20px">${esc(t("r_plan"))}</div>
        <div class="r-plan">${r.milestones.map(m => `<label class="r-ms${m.overdue ? " overdue" : ""}"><input type="checkbox" data-ms="${m.id}" ${m.done ? "checked" : ""}>
          <span><b>${esc(short(m.due_date))}</b> — ${esc(m.title)}</span></label>`).join("")}</div>
        <form class="row" data-add-ms style="gap:6px;margin-top:8px"><input class="input" name="mtitle" placeholder="${esc(t("r_ms_ph"))}" required style="flex:1;min-width:140px">
          <input class="input" type="date" name="due" required style="width:auto"><button class="btn ghost sm" type="submit">${esc(t("add"))}</button></form>
        <div class="section-title" style="margin-top:20px">${esc(t("rt_ratings"))}</div><div data-ratings></div>
        <button class="btn ghost sm" data-add-implant style="margin-top:14px">+ ${esc(t("im_add"))}</button>
      </div></div>
      <div class="row" style="margin-top:20px;gap:8px">
        <button class="btn ghost sm" data-status>${esc(t(r.status === "active" ? "r_finish" : "r_reopen"))}</button>
        ${isAdmin() ? `<button class="btn ghost sm danger" data-del style="margin-left:auto">${esc(t("r_delete"))}</button>` : ""}</div>`;
    const m = modal(r.client_name, body, { wide: true });
    medcardInto($(".modal-body", m.el), r.client_phone, "afterbegin", true);
    const cmp = $("[data-compare]", m.el);
    if (cmp) cmp.onclick = () => openCompare(rPhotos(r).map(p => ({ url: `/api/recovery-photos/${p.id}`, angle: p.angle,
      label: `${short(p.day)}${p.angle ? " · " + t("ang_" + p.angle) : ""}` })), { title: t("cmp_title"), before: t("cmp_before"), after: t("cmp_after") });
    $("[data-ratings]", m.el).innerHTML = r.ratings.length ? r.ratings.map(x =>
      `<div class="small"><b>★ ${x.score}/10</b> · ${esc(t("rt_month").replace("{m}", x.month))}${x.comment ? " — " + esc(x.comment) : ""}</div>`).join("")
      : `<p class="muted small">${esc(t("rt_none"))}</p>`;
    $("[data-add-implant]", m.el).onclick = () => implantForm(r.client_phone, r.id, r.surgery_date, () => { m.close(); recoveryModal(id); });
    const reload = async () => { m.close(); S.me = await api("/api/admin/me"); await show("recovery"); recoveryModal(id); };
    $$("[data-reply]", m.el).forEach(f => f.onsubmit = e => {
      e.preventDefault();
      busy(f.querySelector("button"), async () => {
        await api(`/api/admin/recoveries/${id}/checkins/${f.dataset.reply}/reply`, { method: "POST", body: { text: f.querySelector("input").value } });
        toast(t("saved")); await reload();
      });
    });
    $("[data-save-memo]", m.el).onclick = e => busy(e.target, async () => {
      await api(`/api/admin/recoveries/${id}/instructions`, { method: "POST", body: { instructions: $("[data-memo]", m.el).value } });
      toast(t("saved"));
    });
    $$("[data-ms]", m.el).forEach(cb => cb.onchange = () => api(`/api/admin/recoveries/${id}/milestones/${cb.dataset.ms}`,
      { method: "POST", body: { done: cb.checked } }).then(() => toast(t("saved"))).catch(e => toast(e.message, true)));
    $("[data-add-ms]", m.el).onsubmit = e => {
      e.preventDefault();
      const f = e.target;
      busy(f.querySelector("button"), async () => {
        await api(`/api/admin/recoveries/${id}/milestones`, { method: "POST", body: { title: f.mtitle.value, due_date: f.due.value } });
        await reload();
      });
    };
    $("[data-status]", m.el).onclick = e => busy(e.target, async () => {
      await api(`/api/admin/recoveries/${id}/status`, { method: "POST", body: { status: r.status === "active" ? "finished" : "active" } });
      m.close(); await show("recovery");
    });
    const del = $("[data-del]", m.el);
    if (del) del.onclick = e => { if (confirm(t("r_delete_confirm"))) busy(e.target, async () => {
      await api(`/api/admin/recoveries/${id}`, { method: "DELETE" }); m.close(); await show("recovery"); }); };
  }

  // ---------- Медкарта и импланты ----------
  const sideText = s => s ? t("im_side_" + s) : "";

  async function medcardInto(el, phone, where = "beforeend", compact = false) {
    if (!el || !phone) return;
    let mc;
    try { mc = await api(`/api/admin/medcard?lang=${lang}&phone=${encodeURIComponent(phone)}`); } catch (_) { return; }
    const h = mc.health;
    const flags = h ? (h.flags.length ? h.flags.map(f => `<span class="badge cancelled">⚠ ${esc(f)}</span>`).join(" ")
      : `<span class="badge booked">${esc(t("mc_no_flags"))}</span>`) : `<span class="muted small">${esc(t("mc_no_form"))}</span>`;
    const rows = h && !compact ? `<dl class="kv" style="margin-top:10px">${h.rows.map(r => `<dt>${esc(r.label)}</dt><dd>${esc(r.value)}</dd>`).join("")}</dl>` : "";
    const imp = mc.implants.length ? `<div class="small" style="margin-top:8px">◎ ${mc.implants.map(i =>
      `${esc(i.kind)}${i.side ? " (" + esc(sideText(i.side)) + ")" : ""}: ${esc(i.manufacturer)} ${esc(i.model)} ${esc(i.size)} · <b>${esc(i.serial || "—")}</b>`).join("<br>◎ ")}</div>` : "";
    el.insertAdjacentHTML(where, `<div class="mc-box"><div class="section-title">${esc(t("mc_card"))}${h ? ` <span class="muted small" style="text-transform:none;letter-spacing:0">· ${esc(t("mc_updated"))} ${esc(short(h.updated_at.slice(0, 10)))}</span>` : ""}</div>
      <div class="row" style="gap:6px;margin-top:6px">${flags}</div>
      ${compact && h ? `<details class="small" style="margin-top:6px"><summary>${esc(t("mc_card"))}</summary><dl class="kv" style="margin-top:8px">${h.rows.map(r => `<dt>${esc(r.label)}</dt><dd>${esc(r.value)}</dd>`).join("")}</dl></details>` : rows}
      ${imp}</div>`);
  }

  function implantForm(phone, recoveryId, date, onDone) {
    const m = modal(t("im_add"), `<form class="stack" data-f>
      ${phone ? "" : `<label class="field"><span>${esc(t("im_patient_phone"))}</span><input name="phone" type="tel" required placeholder="+7 7XX XXX XX XX"></label>`}
      <label class="field"><span>${esc(t("im_kind"))}</span><input name="kind" required placeholder="${esc(t("im_kind_ph"))}"></label>
      <div class="grid2"><label class="field"><span>${esc(t("im_manufacturer"))}</span><input name="manufacturer" required></label>
        <label class="field"><span>${esc(t("im_model"))}</span><input name="model"></label></div>
      <div class="grid2"><label class="field"><span>${esc(t("im_size"))}</span><input name="size" placeholder="300 cc"></label>
        <label class="field"><span>${esc(t("im_side"))}</span><select name="side">${["", "left", "right"].map(x => `<option value="${x}">${esc(x ? t("im_side_" + x) : t("im_side_none"))}</option>`).join("")}</select></label></div>
      <div class="grid2"><label class="field"><span>${esc(t("im_serial"))}</span><input name="serial"></label>
        <label class="field"><span>${esc(t("im_date"))}</span><input name="surgery_date" type="date" required value="${date || S.me.clinic.today}"></label></div>
      <label class="field"><span>${esc(t("im_notes"))}</span><input name="notes"></label>
      <div class="error" data-err></div><button class="btn" type="submit">${esc(t("save"))}</button></form>`);
    $("[data-f]", m.el).onsubmit = e => {
      e.preventDefault();
      const f = e.target;
      busy(f.querySelector("[type=submit]"), async () => {
        try {
          await api("/api/admin/implants", { method: "POST", body: { phone: phone || f.phone.value, recovery_id: recoveryId || null,
            surgery_date: f.surgery_date.value, kind: f.kind.value, manufacturer: f.manufacturer.value, model: f.model.value,
            size: f.size.value, side: f.side.value, serial: f.serial.value, notes: f.notes.value } });
          toast(t("saved")); m.close(); onDone && onDone();
        } catch (ex) { $("[data-err]", m.el).textContent = ex.message; }
      });
    };
  }

  async function viewImplants() {
    $("#view").innerHTML = `<div class="toolbar"><input class="input" style="max-width:420px" placeholder="${esc(t("im_search"))}" data-q>
      <button class="btn sm" data-add style="margin-left:auto">+ ${esc(t("im_add"))}</button></div>
      <p class="muted small" style="margin-top:0">${esc(t("im_hint"))}</p><div data-list></div>`;
    let timer;
    const load = async () => {
      const rows = await api(`/api/admin/implants?lang=${lang}&q=${encodeURIComponent($("[data-q]").value)}`);
      $("[data-list]").innerHTML = rows.length ? `<table class="table responsive"><thead><tr><th>${esc(t("r_patient"))}</th><th>${esc(t("im_kind"))}</th>
        <th>${esc(t("im_manufacturer"))}</th><th>${esc(t("im_serial"))}</th><th>${esc(t("im_date"))}</th><th></th></tr></thead><tbody>` +
        rows.map(r => `<tr><td><b>${esc(r.client_name)}</b><br><a class="small" href="tel:${esc(r.client_phone)}">${esc(fmtPhone(r.client_phone))}</a></td>
          <td>${esc(r.kind)}${r.side ? ` <span class="muted small">(${esc(sideText(r.side))})</span>` : ""}</td>
          <td>${esc(r.manufacturer)} ${esc(r.model)}<br><span class="muted small">${esc(r.size)}</span></td>
          <td><b>${esc(r.serial || "—")}</b></td><td>${esc(short(r.surgery_date))}<br><span class="muted small">${esc(r.doctor)}</span></td>
          <td>${isAdmin() ? `<button class="icon-btn" data-del="${r.id}" aria-label="delete">×</button>` : ""}</td></tr>`).join("") + `</tbody></table>`
        : `<p class="muted">${esc(t("im_empty"))}</p>`;
      $$("[data-del]").forEach(b => b.onclick = () => confirm(t("im_delete_confirm")) &&
        api(`/api/admin/implants/${b.dataset.del}`, { method: "DELETE" }).then(load).catch(e => toast(e.message, true)));
    };
    $("[data-q]").oninput = () => { clearTimeout(timer); timer = setTimeout(() => load().catch(e => toast(e.message, true)), 250); };
    $("[data-add]").onclick = () => implantForm(null, null, null, load);
    await load();
  }

  // ---------- Отчёты владельцу ----------
  async function viewReports() {
    S.repDays = S.repDays || 30;
    const r = await api(`/api/admin/reports?days=${S.repDays}`);
    const max = Math.max(1, ...r.funnel.map(f => f.n));
    const src = ["online", "assistant", "waitlist", "admin"];
    $("#view").innerHTML = `<div class="toolbar">${[7, 30, 90].map(d => `<button class="btn ${d === S.repDays ? "" : "ghost"} sm" data-days="${d}">${d} ${esc(t("rep_days"))}</button>`).join("")}
        <button class="btn ghost sm" data-tg style="margin-left:auto">✈ ${esc(t("rep_send_tg"))}</button></div>
      <div class="rep-kpis">
        <div class="rep-kpi"><b>${r.bookings}</b><span>${esc(t("rep_bookings"))}</span></div>
        <div class="rep-kpi"><b>${r.done}</b><span>${esc(t("rep_done"))}</span></div>
        <div class="rep-kpi"><b>${r.reply_hours == null ? "—" : r.reply_hours < 1 ? "&lt; 1" : r.reply_hours}${r.reply_hours != null ? ` ${esc(t("rep_h"))}` : ""}</b><span>${esc(t("rep_reply"))}</span></div>
        <div class="rep-kpi"><b>${fmt(r.accepted_sum)} ₸</b><span>${esc(t("rep_accepted_sum"))}</span></div>
      </div>
      <div class="rep-grid">
        <div class="card"><div class="section-title">${esc(t("rep_funnel"))}</div>
          ${r.funnel.map(f => `<div class="rep-bar"><span>${esc(t("rep_f_" + f.key))}</span><div><i style="width:${Math.round(f.n / max * 100)}%"></i></div><b>${f.n}</b></div>`).join("")}
          <p class="muted small">${esc(t("rep_funnel_note"))}</p></div>
        <div class="card"><div class="section-title">${esc(t("rep_sources"))}</div>
          ${src.map(k => `<div class="rep-row"><span>${esc(t("src_" + k))}</span><b>${r.by_source[k] || 0}</b></div>`).join("")}
          <div class="rep-row"><span>${esc(t("rep_cancelled"))}</span><b>${r.cancelled}</b></div>
          <div class="rep-row"><span>${esc(t("rep_no_show"))}</span><b>${r.no_show}</b></div>
          <div class="rep-row"><span>${esc(t("rep_waitlist"))}</span><b>${r.waitlist} / ${r.waitlist_booked}</b></div></div>
      </div>
      <div class="card" style="margin-top:16px"><div class="section-title">${esc(t("rep_surgeons"))}</div>
        <table class="table responsive"><thead><tr><th>${esc(t("doctor"))}</th><th>${esc(t("rep_visits"))}</th><th>${esc(t("rep_surg"))}</th>
          <th>${esc(t("rep_answers"))}</th><th>${esc(t("rep_alerts"))}</th><th>${esc(t("rep_rating"))}</th></tr></thead><tbody>` +
        r.surgeons.map(s => `<tr><td><b>${esc((lang === "kk" && s.name_kk) || s.name_ru)}</b></td><td>${s.visits_done}</td><td>${s.surgeries}</td>
          <td>${s.consult_answered}</td><td>${s.alerts}</td><td>${s.rating != null ? `<b>${s.rating}</b>/10 <span class="muted small">(${s.ratings})</span>` : "—"}</td></tr>`).join("") +
        `</tbody></table><p class="muted small">${esc(t("rep_rating_note"))}</p></div>`;
    $$("[data-days]").forEach(b => b.onclick = () => { S.repDays = Number(b.dataset.days); show("reports"); });
    $("[data-tg]").onclick = e => busy(e.target, async () => { await api("/api/admin/reports/send", { method: "POST" }); toast(t("rep_sent")); });
  }

  // ---------- Лист ожидания ----------
  async function viewWaitlist() {
    const rows = await api(`/api/admin/waitlist?lang=${lang}`);
    const dd = s => short(s);
    $("#view").innerHTML = `<p class="muted small" style="margin-top:0">${esc(t("wl_hint"))}</p>
      ${rows.length ? `<table class="table responsive"><thead><tr><th>${esc(t("r_patient"))}</th><th>${esc(t("service"))}</th>
        <th>${esc(t("wl_period"))}</th><th>${esc(t("wl_offers"))}</th><th></th></tr></thead><tbody>` +
        rows.map(w => `<tr><td><b>${esc(w.client_name)}</b><br><a class="small" href="tel:${esc(w.client_phone)}">${esc(fmtPhone(w.client_phone))}</a></td>
          <td>${esc(w.service || t("wl_any"))}<br><span class="muted small">${esc(w.doctor || t("wl_any_doctor"))}</span>${w.note ? `<br><span class="small">💬 ${esc(w.note)}</span>` : ""}</td>
          <td class="small">${esc(dd(w.date_from))} — ${esc(dd(w.date_to))}</td>
          <td class="small">${w.status === "booked" ? `<span class="badge booked">${esc(t("wl_booked"))}</span>`
            : w.offers.length ? w.offers.slice(0, 3).map(o => `${esc(short(o.date))} ${o.time}`).join("<br>") + (w.offers.length > 3 ? ` +${w.offers.length - 3}` : "")
            : `<span class="muted">${esc(t("wl_none"))}</span>`}</td>
          <td>${w.status === "active" ? `<button class="icon-btn" data-del="${w.id}" aria-label="remove">×</button>` : ""}</td></tr>`).join("") + `</tbody></table>`
        : `<p class="muted">${esc(t("wl_empty"))}</p>`}`;
    $$("[data-del]").forEach(b => b.onclick = () => confirm(t("wl_del_confirm")) &&
      api(`/api/admin/waitlist/${b.dataset.del}`, { method: "DELETE" }).then(() => show("waitlist")).catch(e => toast(e.message, true)));
  }

  // ---------- Сметы и согласия ----------
  const dcBadge = s => `<span class="badge ${{ accepted: "booked", signed: "booked", sent: "c-new", pending: "c-new", declined: "cancelled", draft: "c-closed" }[s] || ""}">${esc(t("dc_st_" + s))}</span>`;
  const svcOpts = (sel = "") => `<option value="">—</option>` + S.services.filter(s => s.active).map(s => `<option value="${s.id}" ${String(s.id) === String(sel) ? "selected" : ""}>${esc(svcName(s))}</option>`).join("");
  const docOpts2 = () => S.doctors.filter(d => d.active).map(d => `<option value="${d.id}">${esc(docName(d))}</option>`).join("");

  async function viewDocs() {
    if (!S.me.clinic.features.includes("documents")) {
      $("#view").innerHTML = `<div class="card placeholder"><div class="big">▤</div><p>${esc(t("consult_plan"))}</p></div>`;
      return;
    }
    if (!S.doctors.length) await loadRefs();
    S.dTab = S.dTab || "estimates";
    const rows = await api(`/api/admin/${S.dTab}`);
    const est = S.dTab === "estimates";
    $("#view").innerHTML = `<div class="toolbar">
        ${["estimates", "consents"].map(f => `<button class="btn ${f === S.dTab ? "" : "ghost"} sm" data-dt="${f}">${esc(t("dc_" + f))}</button>`).join("")}
        <button class="btn sm" data-new style="margin-left:auto">+ ${esc(t(est ? "dc_new_estimate" : "dc_new_consent"))}</button></div>
      <p class="muted small" style="margin-top:0">${esc(t(est ? "dc_est_hint" : "dc_con_hint"))}</p>
      ${rows.length ? `<table class="table responsive"><thead><tr><th>${esc(t("r_patient"))}</th><th>${esc(t("dc_doc"))}</th>
        ${est ? `<th>${esc(t("dc_total"))}</th>` : ""}<th>${esc(t("status"))}</th><th>${esc(t("dc_date"))}</th></tr></thead><tbody>` +
        rows.map(r => `<tr class="click" data-d="${r.id}"><td><b>${esc(r.client_name)}</b><br><span class="muted small">${esc(fmtPhone(r.client_phone))}</span></td>
          <td>${esc(r.title)}${r.client_comment ? `<br><span class="small">💬 ${esc(r.client_comment)}</span>` : ""}</td>
          ${est ? `<td class="price">${fmt(r.total)} ₸</td>` : ""}<td>${dcBadge(r.status)}</td>
          <td class="small">${esc(short((r.decided_at || r.signed_at || r.created_at).slice(0, 10)))}</td></tr>`).join("") + `</tbody></table>`
        : `<p class="muted">${esc(t("dc_empty"))}</p>`}`;
    $$("[data-dt]").forEach(b => b.onclick = () => { S.dTab = b.dataset.dt; show("docs"); });
    $$("[data-d]").forEach(tr => tr.onclick = () => est ? estimateModal(Number(tr.dataset.d)).catch(e => toast(e.message, true))
      : consentModal(rows.find(r => r.id === Number(tr.dataset.d))));
    $("[data-new]").onclick = est ? newEstimate : newConsent;
  }

  function newEstimate() {
    const m = modal(t("dc_new_estimate"), `<form class="stack" data-f>
      <label class="field"><span>${esc(t("r_phone"))}</span><input name="phone" type="tel" required placeholder="+7 7XX XXX XX XX"></label>
      ${isAdmin() ? `<label class="field"><span>${esc(t("doctor"))}</span><select name="doctor_id">${docOpts2()}</select></label>` : ""}
      <label class="field"><span>${esc(t("service"))}</span><select name="service_id">${svcOpts()}</select></label>
      <p class="muted small" style="margin:0">${esc(t("dc_auto_items"))}</p>
      <div class="error" data-err></div><button class="btn" type="submit">${esc(t("dc_create"))}</button></form>`);
    $("[data-f]", m.el).onsubmit = e => {
      e.preventDefault();
      const f = e.target;
      busy(f.querySelector("[type=submit]"), async () => {
        try {
          const r = await api("/api/admin/estimates", { method: "POST", body: { phone: f.phone.value, lang,
            doctor_id: f.doctor_id ? Number(f.doctor_id.value) : null, service_id: f.service_id.value ? Number(f.service_id.value) : null } });
          m.close(); S.dTab = "estimates"; await show("docs"); estimateModal(r.id);
        } catch (ex) { $("[data-err]", m.el).textContent = ex.message; }
      });
    };
  }

  async function estimateModal(id) {
    const e = await api(`/api/admin/estimates/${id}`);
    const locked = e.status === "accepted";
    const row = (i = { title: "", qty: 1, price: 0 }) => `<div class="dc-item" data-item>
      <input class="input" data-k="title" value="${esc(i.title)}" placeholder="${esc(t("dc_item"))}" ${locked ? "disabled" : ""}>
      <input class="input" data-k="qty" type="number" min="1" value="${i.qty}" ${locked ? "disabled" : ""}>
      <input class="input" data-k="price" type="number" min="0" step="1000" value="${i.price}" ${locked ? "disabled" : ""}>
      ${locked ? "" : `<button type="button" class="icon-btn" data-rm aria-label="remove">×</button>`}</div>`;
    const m = modal(e.title, `<form class="stack" data-f>
      <div class="row" style="justify-content:space-between"><span><b>${esc(e.client_name)}</b> · ${esc(fmtPhone(e.client_phone))}</span>${dcBadge(e.status)}</div>
      ${e.client_comment ? `<div class="card small">💬 ${esc(e.client_comment)}</div>` : ""}
      <label class="field"><span>${esc(t("dc_doc"))}</span><input name="mtitle" value="${esc(e.title)}" ${locked ? "disabled" : ""}></label>
      <div class="dc-item dc-head"><span>${esc(t("dc_item"))}</span><span>${esc(t("dc_qty"))}</span><span>${esc(t("dc_price"))}</span><span></span></div>
      <div data-items>${e.items.map(row).join("")}</div>
      ${locked ? "" : `<button type="button" class="btn ghost sm" data-addrow style="justify-self:start">+ ${esc(t("dc_add_row"))}</button>`}
      <div class="dc-total-a"><span>${esc(t("dc_total"))}</span><b data-total></b></div>
      <div class="grid2"><label class="field"><span>${esc(t("dc_valid"))}</span><input name="valid_until" type="date" value="${e.valid_until || ""}" ${locked ? "disabled" : ""}></label></div>
      <label class="field"><span>${esc(t("dc_notes"))}</span><textarea name="notes" rows="3" placeholder="${esc(t("dc_notes_ph"))}" ${locked ? "disabled" : ""}>${esc(e.notes)}</textarea></label>
      <div class="error" data-err></div></form>`, { wide: true, foot: `
      ${locked ? "" : `<button class="btn ghost" data-save>${esc(t("save"))}</button><button class="btn" data-send>${esc(t(e.status === "draft" ? "dc_send_patient" : "dc_resend"))}</button>`}
      <a class="btn ghost" href="/${lang}/doc/estimate/${id}" target="_blank">${esc(t("dc_print"))}</a>
      ${!locked || isAdmin() ? `<button class="btn ghost danger" data-del style="margin-left:auto">${esc(t("dc_delete"))}</button>` : ""}` });
    const box = $("[data-items]", m.el);
    const items = () => $$("[data-item]", box).map(r => ({ title: $("[data-k=title]", r).value, qty: Number($("[data-k=qty]", r).value) || 1, price: Number($("[data-k=price]", r).value) || 0 }));
    const recalc = () => { $("[data-total]", m.el).textContent = fmt(items().filter(i => i.title.trim()).reduce((s, i) => s + i.qty * i.price, 0)) + " ₸"; };
    const wire = () => { $$("[data-rm]", box).forEach(b => b.onclick = () => { b.closest("[data-item]").remove(); recalc(); }); };
    box.oninput = recalc; wire(); recalc();
    const add = $("[data-addrow]", m.el);
    if (add) add.onclick = () => { box.insertAdjacentHTML("beforeend", row()); wire(); $$("[data-k=title]", box).pop().focus(); };
    const f = $("[data-f]", m.el);
    const save = () => api(`/api/admin/estimates/${id}`, { method: "PUT", body: { title: f.mtitle.value, items: items(), valid_until: f.valid_until.value || null, notes: f.notes.value } });
    const fail = ex => { $("[data-err]", m.el).textContent = ex.message; };
    const sv = $("[data-save]", m.el);
    if (sv) sv.onclick = () => busy(sv, async () => { try { await save(); toast(t("saved")); m.close(); show("docs"); } catch (ex) { fail(ex); } });
    const sn = $("[data-send]", m.el);
    if (sn) sn.onclick = () => busy(sn, async () => {
      try { await save(); await api(`/api/admin/estimates/${id}/send`, { method: "POST" }); toast(t("dc_sent")); m.close(); show("docs"); } catch (ex) { fail(ex); }
    });
    const dl = $("[data-del]", m.el);
    if (dl) dl.onclick = () => confirm(t("dc_delete_confirm")) && api(`/api/admin/estimates/${id}`, { method: "DELETE" }).then(() => { m.close(); show("docs"); }).catch(fail);
  }

  function newConsent() {
    const m = modal(t("dc_new_consent"), `<form class="stack" data-f>
      <label class="field"><span>${esc(t("r_phone"))}</span><input name="phone" type="tel" required placeholder="+7 7XX XXX XX XX"></label>
      <div class="grid2">${isAdmin() ? `<label class="field"><span>${esc(t("doctor"))}</span><select name="doctor_id">${docOpts2()}</select></label>` : ""}
      <label class="field"><span>${esc(t("service"))}</span><select name="service_id">${svcOpts()}</select></label></div>
      <button type="button" class="btn ghost sm" data-tpl style="justify-self:start">${esc(t("dc_fill_tpl"))}</button>
      <label class="field"><span>${esc(t("dc_doc"))}</span><input name="mtitle" required></label>
      <label class="field"><span>${esc(t("dc_text"))}</span><textarea name="body" rows="14" required></textarea></label>
      <p class="muted small" style="margin:0">${esc(t("dc_legal"))}</p>
      <div class="error" data-err></div><button class="btn" type="submit">${esc(t("dc_send_patient"))}</button></form>`, { wide: true });
    const f = $("[data-f]", m.el), err = $("[data-err]", m.el);
    const ids = () => ({ doctor_id: f.doctor_id ? Number(f.doctor_id.value) : null, service_id: f.service_id.value ? Number(f.service_id.value) : null });
    $("[data-tpl]", m.el).onclick = e => busy(e.target, async () => {
      err.textContent = "";
      const q = ids();
      try {
        const r = await api(`/api/admin/consents/template?lang=${lang}&phone=${encodeURIComponent(f.phone.value)}` +
          (q.doctor_id ? `&doctor_id=${q.doctor_id}` : "") + (q.service_id ? `&service_id=${q.service_id}` : ""));
        f.mtitle.value = r.title; f.body.value = r.body;
      } catch (ex) { err.textContent = ex.message; }
    });
    f.onsubmit = e => {
      e.preventDefault();
      busy(f.querySelector("[type=submit]"), async () => {
        try {
          await api("/api/admin/consents", { method: "POST", body: { phone: f.phone.value, lang, title: f.mtitle.value, body: f.body.value, ...ids() } });
          toast(t("dc_sent")); m.close(); S.dTab = "consents"; show("docs");
        } catch (ex) { err.textContent = ex.message; }
      });
    };
  }

  function consentModal(c) {
    const signed = c.status === "signed";
    const m = modal(c.title, `<div class="stack">
      <div class="row" style="justify-content:space-between"><span><b>${esc(c.client_name)}</b> · ${esc(fmtPhone(c.client_phone))}</span>${dcBadge(c.status)}</div>
      ${signed ? `<div class="card small">✓ ${esc(t("dc_signed_by"))}: <b>${esc(c.signed_name)}</b><br>${esc(c.signed_at)} UTC · IP ${esc(c.signed_ip)}<br>
        <span class="muted" style="word-break:break-all">SHA-256 ${esc(c.body_hash)}</span></div>` : ""}
      <div class="dc-text-a">${esc(c.body)}</div></div>`, { wide: true, foot: `
      <a class="btn ghost" href="/${lang}/doc/consent/${c.id}" target="_blank">${esc(t("dc_print"))}</a>
      ${signed ? "" : `<button class="btn ghost danger" data-del style="margin-left:auto">${esc(t("dc_delete"))}</button>`}` });
    const dl = $("[data-del]", m.el);
    if (dl) dl.onclick = () => confirm(t("dc_delete_confirm")) && api(`/api/admin/consents/${c.id}`, { method: "DELETE" }).then(() => { m.close(); show("docs"); }).catch(e => toast(e.message, true));
  }

  // ---------- Услуги ----------
  async function viewServices() {
    await loadRefs();
    $("#view").innerHTML = `<div class="toolbar"><button class="btn" data-add>+ ${esc(t("add"))}</button></div>
      <table class="table responsive"><thead><tr><th>${esc(t("title_svc"))}</th><th>${esc(t("category"))}</th><th>${esc(t("price_from"))}</th><th>${esc(t("doctors_do"))}</th><th></th></tr></thead><tbody>` +
      S.services.map(s => `<tr class="click ${s.active ? "" : "inactive"}" data-id="${s.id}"><td><b>${esc(svcName(s))}</b><br><span class="muted small">${esc(lang === "kk" ? s.name_ru : s.name_kk)}</span></td>
        <td>${esc((lang === "kk" && s.category_kk) || s.category_ru)}</td>
        <td class="price">${fmt(s.price_from)}${s.price_to && s.price_to !== s.price_from ? " – " + fmt(s.price_to) : ""} ₸</td>
        <td class="small">${s.doctor_ids.map(id => S.doctors.find(d => d.id === id)).filter(Boolean).map(d => esc(docName(d).split(" ")[0])).join(", ") || "—"}</td>
        <td>${s.active ? "" : `<span class="badge">${esc(t("hidden"))}</span>`}</td></tr>`).join("") + `</tbody></table>`;
    $("[data-add]").onclick = () => serviceForm(null);
    $$("[data-id]").forEach(tr => tr.onclick = () => serviceForm(S.services.find(s => s.id === Number(tr.dataset.id))));
  }

  const bi = (label, name, v, { area = false, max = 200 } = {}) => `<div class="grid2">
    ${["ru", "kk"].map(l => `<label class="field"><span>${esc(label)}<span class="lang-tag">${l === "ru" ? "РУС" : "ҚАЗ"}</span></span>
      ${area ? `<textarea name="${name}_${l}" rows="3" maxlength="${max}">${esc(v[name + "_" + l] || "")}</textarea>`
             : `<input name="${name}_${l}" maxlength="${max}" value="${esc(v[name + "_" + l] || "")}">`}</label>`).join("")}</div>`;

  function serviceForm(s) {
    const v = s || { active: true, price_from: 0, price_to: 0, sort: S.services.length, doctor_ids: [] };
    const m = modal(s ? svcName(s) : t("add"), `<form class="stack" data-f>
      ${bi(t("title_svc"), "name", v, { max: 150 })}${bi(t("category"), "category", v, { max: 80 })}
      ${bi(t("description"), "desc", v, { area: true, max: 1000 })}${bi(t("duration"), "duration", v, { max: 60 })}
      <div class="grid3"><label class="field"><span>${esc(t("price_from"))}</span><input name="price_from" type="number" min="0" step="1000" value="${v.price_from}"></label>
        <label class="field"><span>${esc(t("price_to"))}</span><input name="price_to" type="number" min="0" step="1000" value="${v.price_to}"></label>
        <label class="field"><span>${esc(t("sort"))}</span><input name="sort" type="number" value="${v.sort}"></label></div>
      <div class="field"><span>${esc(t("doctors_do"))}</span><div class="checks">${S.doctors.map(d => `<label><input type="checkbox" name="doc" value="${d.id}" ${v.doctor_ids.includes(d.id) ? "checked" : ""}>${esc(docName(d))}</label>`).join("")}</div></div>
      <div class="checks"><label><input type="checkbox" name="active" ${v.active ? "checked" : ""}>${esc(t("show_on_site"))}</label></div>
      <div class="error" data-err></div></form>`,
      { wide: true, foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn" data-save>${esc(t("save"))}</button>` });
    $("[data-save]", m.el).onclick = e => busy(e.target, async () => {
      const f = $("[data-f]", m.el), body = {};
      for (const k of ["name", "category", "desc", "duration"]) for (const l of ["ru", "kk"]) body[`${k}_${l}`] = f[`${k}_${l}`].value.trim();
      Object.assign(body, { price_from: Number(f.price_from.value) || 0, price_to: Number(f.price_to.value) || 0, sort: Number(f.sort.value) || 0,
        active: f.active.checked, doctor_ids: $$("[name=doc]:checked", f).map(x => Number(x.value)) });
      try { await api(s ? `/api/admin/services/${s.id}` : "/api/admin/services", { method: s ? "PUT" : "POST", body }); }
      catch (ex) { $("[data-err]", m.el).textContent = ex.message; return; }
      m.close(); toast(t("saved")); show("services");
    });
  }

  // ---------- Врачи ----------
  async function viewDoctors() {
    await loadRefs();
    $("#view").innerHTML = `<div class="toolbar"><button class="btn" data-add>+ ${esc(t("add"))}</button></div><div class="doc-grid">` +
      S.doctors.map(d => `<div class="doc ${d.active ? "" : "inactive"}" data-id="${d.id}"><div class="ph">${d.photo_url ? `<img src="${esc(d.photo_url)}" alt="">` : esc(initials(d.name_ru))}</div>
        <div class="b"><h3>${esc(docName(d))}</h3><div class="muted small">${esc((lang === "kk" && d.title_kk) || d.title_ru)}</div>
        <div class="small" style="margin-top:6px">${d.work_days.split(",").filter(Boolean).map(x => t("wd")[x - 1]).join(" ")} · ${d.work_start}–${d.work_end}</div></div></div>`).join("") + `</div>`;
    $("[data-add]").onclick = () => doctorForm(null);
    $$("[data-id]").forEach(el => el.onclick = () => doctorForm(S.doctors.find(d => d.id === Number(el.dataset.id))));
  }

  function doctorForm(d) {
    const v = d || { active: true, experience: 0, slot_minutes: 40, work_start: "10:00", work_end: "18:00", break_start: "13:00", break_end: "14:00",
                     work_days: "1,2,3,4,5", sort: S.doctors.length, service_ids: [] };
    const days = v.work_days.split(",").map(Number);
    const m = modal(d ? docName(d) : t("add"), `<form class="stack" data-f>
      ${d ? `<div class="row"><div class="doc" style="width:96px;cursor:default"><div class="ph" style="aspect-ratio:1;font-size:30px" data-ph>${d.photo_url ? `<img src="${esc(d.photo_url)}" alt="">` : esc(initials(d.name_ru))}</div></div>
        <label class="btn ghost sm">${esc(t("upload_photo"))}<input type="file" accept="image/jpeg,image/png,image/webp" hidden data-photo></label></div>` : ""}
      ${bi(t("full_name"), "name", v, { max: 120 })}${bi(t("position"), "title", v, { max: 150 })}${bi(t("bio"), "bio", v, { area: true, max: 2000 })}
      <div class="section-title">${esc(t("schedule"))}</div>
      <div class="field"><span>${esc(t("work_days"))}</span><div class="checks">${t("wd").map((w, i) => `<label><input type="checkbox" name="wd" value="${i + 1}" ${days.includes(i + 1) ? "checked" : ""}>${w}</label>`).join("")}</div></div>
      <div class="grid4"><label class="field"><span>${esc(t("work_from"))}</span><input type="time" name="work_start" value="${v.work_start}"></label>
        <label class="field"><span>${esc(t("work_to"))}</span><input type="time" name="work_end" value="${v.work_end}"></label>
        <label class="field"><span>${esc(t("break_from"))}</span><input type="time" name="break_start" value="${v.break_start}"></label>
        <label class="field"><span>${esc(t("break_to"))}</span><input type="time" name="break_end" value="${v.break_end}"></label></div>
      <div class="grid3"><label class="field"><span>${esc(t("slot_len"))}</span><input type="number" name="slot_minutes" min="10" max="240" step="5" value="${v.slot_minutes}"></label>
        <label class="field"><span>${esc(t("experience"))}</span><input type="number" name="experience" min="0" max="70" value="${v.experience}"></label>
        <label class="field"><span>${esc(t("sort"))}</span><input type="number" name="sort" value="${v.sort}"></label></div>
      <div class="field"><span>${esc(t("services_do"))}</span><div class="checks">${S.services.map(s => `<label><input type="checkbox" name="svc" value="${s.id}" ${v.service_ids.includes(s.id) ? "checked" : ""}>${esc(svcName(s))}</label>`).join("")}</div></div>
      <div class="checks"><label><input type="checkbox" name="active" ${v.active ? "checked" : ""}>${esc(t("doctor_active"))}</label></div>
      <div class="error" data-err></div></form>`,
      { wide: true, foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn" data-save>${esc(t("save"))}</button>` });
    const ph = $("[data-photo]", m.el);
    if (ph) ph.onchange = async () => {
      const fd = new FormData(); fd.append("file", ph.files[0]);
      try { const r = await api(`/api/admin/doctors/${d.id}/photo`, { method: "POST", form: fd });
        $("[data-ph]", m.el).innerHTML = `<img src="${esc(r.photo_url)}" alt="">`; d.photo_url = r.photo_url; toast(t("saved")); }
      catch (e) { toast(e.message, true); }
    };
    $("[data-save]", m.el).onclick = e => busy(e.target, async () => {
      const f = $("[data-f]", m.el), body = {};
      for (const k of ["name", "title", "bio"]) for (const l of ["ru", "kk"]) body[`${k}_${l}`] = f[`${k}_${l}`].value.trim();
      Object.assign(body, { work_start: f.work_start.value, work_end: f.work_end.value, break_start: f.break_start.value, break_end: f.break_end.value,
        slot_minutes: Number(f.slot_minutes.value), experience: Number(f.experience.value) || 0, sort: Number(f.sort.value) || 0,
        work_days: $$("[name=wd]:checked", f).map(x => x.value).join(","), active: f.active.checked,
        service_ids: $$("[name=svc]:checked", f).map(x => Number(x.value)) });
      try { await api(d ? `/api/admin/doctors/${d.id}` : "/api/admin/doctors", { method: d ? "PUT" : "POST", body }); }
      catch (ex) { $("[data-err]", m.el).textContent = ex.message; return; }
      m.close(); toast(t("saved")); show("doctors");
    });
  }

  // ---------- Сотрудники ----------
  async function viewUsers() {
    await loadRefs();
    const users = await api("/api/admin/users");
    $("#view").innerHTML = `<div class="toolbar"><button class="btn" data-add>+ ${esc(t("add"))}</button></div>
      <table class="table responsive"><thead><tr><th>${esc(t("full_name"))}</th><th>${esc(t("login"))}</th><th>${esc(t("role"))}</th><th>${esc(t("doctor"))}</th><th></th></tr></thead><tbody>` +
      users.map(u => `<tr class="click ${u.active ? "" : "inactive"}" data-id="${u.id}"><td><b>${esc(u.name)}</b></td><td>${esc(u.login)}</td><td>${esc(t("role_" + u.role))}</td>
        <td>${esc(u.doctor_id ? docName(S.doctors.find(d => d.id === u.doctor_id) || { name_ru: "" }) : "—")}</td>
        <td>${u.active ? "" : `<span class="badge cancelled">off</span>`}</td></tr>`).join("") + `</tbody></table>`;
    $("[data-add]").onclick = () => userForm(null);
    $$("[data-id]").forEach(tr => tr.onclick = () => userForm(users.find(u => u.id === Number(tr.dataset.id))));
  }

  function userForm(u) {
    const v = u || { login: "", name: "", role: "surgeon", doctor_id: null, active: 1 };
    const m = modal(u ? u.name : t("add"), `<form class="stack" data-f>
      <div class="grid2"><label class="field"><span>${esc(t("full_name"))}</span><input name="name" value="${esc(v.name)}" required minlength="2"></label>
        <label class="field"><span>${esc(t("login"))}</span><input name="login" value="${esc(v.login)}" required pattern="[a-zA-Z0-9_.\\-]{3,40}"></label></div>
      <div class="grid2"><label class="field"><span>${esc(t("role"))}</span><select name="role">
          <option value="surgeon" ${v.role === "surgeon" ? "selected" : ""}>${esc(t("role_surgeon"))}</option>
          <option value="admin" ${v.role === "admin" ? "selected" : ""}>${esc(t("role_admin"))}</option></select></label>
        <label class="field"><span>${esc(t("linked_doctor"))}</span><select name="doctor_id"><option value="">—</option>
          ${S.doctors.map(d => `<option value="${d.id}" ${d.id === v.doctor_id ? "selected" : ""}>${esc(docName(d))}</option>`).join("")}</select></label></div>
      <label class="field"><span>${esc(u ? t("new_password") : t("password"))}</span><input name="password" type="password" minlength="6" autocomplete="new-password" ${u ? "" : "required"}></label>
      <div class="checks"><label><input type="checkbox" name="active" ${v.active ? "checked" : ""}>${esc(t("user_active"))}</label></div>
      <div class="error" data-err></div></form>`,
      { foot: `<button class="btn ghost" data-x>${esc(t("cancel"))}</button><button class="btn" data-save>${esc(t("save"))}</button>` });
    $("[data-save]", m.el).onclick = e => busy(e.target, async () => {
      const f = $("[data-f]", m.el);
      if (!f.reportValidity()) return;
      const body = { name: f.name.value.trim(), login: f.login.value.trim(), role: f.role.value,
        doctor_id: f.doctor_id.value ? Number(f.doctor_id.value) : null, password: f.password.value || null, active: f.active.checked };
      try { await api(u ? `/api/admin/users/${u.id}` : "/api/admin/users", { method: u ? "PUT" : "POST", body }); }
      catch (ex) { $("[data-err]", m.el).textContent = ex.message; return; }
      m.close(); toast(t("saved")); show("users");
    });
  }

  // ---------- Настройки ----------
  async function viewSettings() {
    const { settings: s, plan, plans, telegram_token: tgToken } = await api("/api/admin/settings");
    const lim = x => x == null ? t("unlimited") : x;
    $("#view").innerHTML = `<form class="stack" data-f>
      <div class="card stack"><div class="section-title">${esc(t("clinic"))} · ${esc(t("texts"))}</div>
        ${bi(t("brand"), "brand", s, { max: 80 })}${bi(t("tagline"), "tagline", s, { max: 150 })}
        ${bi(t("hero"), "hero", s, { max: 200 })}${bi(t("about"), "about", s, { area: true, max: 2000 })}</div>
      <div class="card stack"><div class="section-title">${esc(t("contacts"))}</div>
        ${bi(t("address"), "address", s)}${bi(t("hours"), "hours", s, { max: 120 })}
        <div class="grid2"><label class="field"><span>${esc(t("phone"))}</span><input name="phone" value="${esc(s.phone)}"></label>
          <label class="field"><span>WhatsApp</span><input name="whatsapp" value="${esc(s.whatsapp)}" placeholder="77001234567"></label>
          <label class="field"><span>Instagram</span><input name="instagram" value="${esc(s.instagram)}"></label>
          <label class="field"><span>Email</span><input name="email" type="email" value="${esc(s.email)}"></label></div>
        <label class="field"><span>Google Maps</span><input name="map_query" value="${esc(s.map_query)}"></label></div>
      <div class="card stack"><div class="section-title">Telegram</div>
        <p class="muted small" style="margin:0">${esc(t("tg_help"))}</p>
        ${tgToken ? "" : `<p class="small" style="margin:0;color:var(--danger)">${esc(t("tg_no_token"))}</p>`}
        <div class="row" style="gap:10px;align-items:end;flex-wrap:wrap"><label class="field" style="flex:1;min-width:200px"><span>${esc(t("tg_chat"))}</span>
          <input name="telegram_chat_id" value="${esc(s.telegram_chat_id)}" placeholder="-1001234567890"></label>
          <button type="button" class="btn ghost" data-tgtest>${esc(t("tg_test"))}</button></div></div>
      <div class="card stack"><div class="section-title">${esc(t("rules"))}</div>
        <div class="grid3"><label class="field"><span>${esc(t("days_ahead"))}</span><input type="number" name="booking_days_ahead" min="1" max="365" value="${s.booking_days_ahead}"></label>
          <label class="field"><span>${esc(t("lead"))}</span><input type="number" name="min_lead_minutes" min="0" step="30" value="${s.min_lead_minutes}"></label>
          <label class="field"><span>${esc(t("max_active"))}</span><input type="number" name="max_active_per_phone" min="1" max="20" value="${s.max_active_per_phone}"></label></div></div>
      <div class="row"><button class="btn" type="submit">${esc(t("save"))}</button><span class="error" data-err></span></div>
      <div class="card stack"><div class="section-title">${esc(t("plan"))}</div><div class="plan-cards">` +
      plans.map(p => `<div class="plan-card ${p.code === plan ? "current" : ""}"><h3>${esc(p.name)}</h3>
        <div class="price">${fmt(p.price_kzt)} ${esc(t("per_month"))}</div>
        ${p.code === plan ? `<span class="badge booked">${esc(t("current_plan"))}</span>` : ""}
        <ul>${p.features.map(f => `<li>${esc(t("f_" + f))}</li>`).join("")}
          <li>${esc(lim(p.limits.doctors))} ${esc(t("doctors_lim"))}, ${esc(lim(p.limits.staff_users))} ${esc(t("staff_lim"))}</li></ul></div>`).join("") +
      `</div></div></form>`;
    $("[data-f]").onsubmit = e => {
      e.preventDefault();
      busy(e.submitter || $("[data-f] [type=submit]"), async () => {
        const f = e.target, body = {};
        for (const k of ["brand", "tagline", "hero", "about", "address", "hours"]) for (const l of ["ru", "kk"]) body[`${k}_${l}`] = f[`${k}_${l}`].value;
        for (const k of ["phone", "whatsapp", "instagram", "email", "map_query", "telegram_chat_id", "booking_days_ahead", "min_lead_minutes", "max_active_per_phone"]) body[k] = f[k].value;
        try { await api("/api/admin/settings", { method: "PUT", body }); } catch (ex) { $("[data-err]").textContent = ex.message; return; }
        $("[data-err]").textContent = ""; toast(t("saved"));
      });
    };
    $("[data-tgtest]").onclick = e => busy(e.target, async () => {
      const f = $("[data-f]");
      const body = { telegram_chat_id: f.telegram_chat_id.value };
      await api("/api/admin/settings", { method: "PUT", body });
      await api("/api/admin/telegram/test", { method: "POST" });
      toast(t("tg_ok"));
    });
  }

  const VIEWS = { schedule: viewSchedule, waitlist: viewWaitlist, reports: viewReports, clients: viewClients, consult: viewConsult, recovery: viewRecovery, implants: viewImplants, docs: viewDocs, services: viewServices,
                  doctors: viewDoctors, users: viewUsers, settings: viewSettings };

  // ---------- Вход ----------
  function showLogin() {
    S.me = null; $("#app").hidden = true; $("#login").hidden = false; renderChrome();
  }

  $("#login-form").onsubmit = async e => {
    e.preventDefault();
    const f = e.target, err = $("#login-err"); err.textContent = "";
    try {
      const u = await api("/api/auth/login", { method: "POST", body: { login: f.login.value, password: f.password.value } });
      if (u.role === "client") { await api("/api/auth/logout", { method: "POST" }); err.textContent = t("no_access"); return; }
      start();
    } catch (ex) { err.textContent = ex.status === 401 ? t("bad_login") : ex.message; }
  };
  $("#logout").onclick = async e => { e.preventDefault(); await api("/api/auth/logout", { method: "POST" }); showLogin(); };

  async function start() {
    try { S.me = await api("/api/admin/me"); }
    catch (e) { return showLogin(); }
    $("#login").hidden = true; $("#app").hidden = false;
    show(S.view);
  }
  start();
})();
