 # ============================================================================
 # АВТО-ПЕРЕНОС НОВОСТЕЙ: люберцы.рф → lubernet.ru
 # Версия: 42.0 | FIX: Сканирование только 22 страниц lubernet.ru
 # ============================================================================
 
 CONFIG = {
-    'LOGIN': "ваш_логин",
-    'PASSWORD': "ваш_пароль",
+    'LOGIN': "ваш_логин_или_LUBERNET_LOGIN",
+    'PASSWORD': "ваш_пароль_или_LUBERNET_PASSWORD",
     
     # Источник (Drupal 7)
     'SOURCE_URL': "https://люберцы.рф/новости",
     'SOURCE_BASE': "https://люберцы.рф",
+    'REGIONS_URL': "https://regions.ru/lyubertsy/news",
+    'REGIONS_BASE': "https://regions.ru",
     
     # Цель (lubernet.ru)
     'TARGET_ADD': "https://lubernet.ru/news/?id=2&addnew",
     'TARGET_LIST': "https://lubernet.ru/news/?id=2",
     'TARGET_LOGIN': "https://lubernet.ru/login/",
     
     # Диапазон дат для парсинга
     'DATE_START': "2026-02-25",
     'DATE_END': "2026-02-28",
     
     # Максимум страниц для парсинга
     'MAX_SOURCE_PAGES': 22,      # люберцы.рф: страницы 0-21
     'MAX_TARGET_PAGES': 22,      # ✅ lubernet.ru: только 22 страницы (было 1440)
     
     'MAX_NEWS': 100,
     'DELAY': 10,
+    'HEADLESS': False,
     
     # Папка для фото
     'PHOTOS_FOLDER': r"C:\Users\Dolphin\Pictures",
     
     # Браузер
     'CHROME_BROWSER': r"C:\Users\Dolphin\Downloads\chrome-win64\chrome.exe",
     'CHROMEDRIVER_PATH': r"C:\Users\Dolphin\Downloads\chromedriver-win64\chromedriver.exe",
 }
 
 import requests, re, time, os, glob
 from datetime import datetime, timedelta
 from bs4 import BeautifulSoup
 from selenium import webdriver
 from selenium.webdriver.common.by import By
 from selenium.webdriver.support.ui import WebDriverWait
 from selenium.webdriver.chrome.options import Options
 from selenium.webdriver.chrome.service import Service
 from selenium.webdriver.support import expected_conditions as EC
 
+# Можно хранить креды в переменных окружения:
+# LUBERNET_LOGIN и LUBERNET_PASSWORD
+CONFIG['LOGIN'] = os.getenv("LUBERNET_LOGIN", CONFIG['LOGIN'])
+CONFIG['PASSWORD'] = os.getenv("LUBERNET_PASSWORD", CONFIG['PASSWORD'])
+
 # ==================== УТИЛИТЫ ====================
 
 def clean(t):
     """Очистка текста от лишних пробелов"""
     return re.sub(r'\s+', ' ', t or '').strip()
 
+def show_progress(prefix, current, total):
+    """Отображение прогресса в процентах (формат 0,00%)."""
+    if total <= 0:
+        return
+    percent = (current / total) * 100
+    print(f"\r{prefix}: {percent:.2f}% ({current}/{total})", end='', flush=True)
+    if current >= total:
+        print()
+
 def normalize_text(text):
     """Нормализация текста для сравнения"""
     if not text:
         return ""
     text = re.sub(r'\s+', ' ', text).strip().lower()
     text = re.sub(r'[^\w\s]', '', text)
     return text
 
 def texts_are_similar(text1, text2, threshold=0.7):
     """Проверка схожести текстов"""
     if not text1 or not text2:
         return False
     
     text1_norm = normalize_text(text1)
     text2_norm = normalize_text(text2)
     
     if text1_norm == text2_norm:
         return True
     
     if len(text1_norm) > 20 and len(text2_norm) > 20:
         if text1_norm in text2_norm or text2_norm in text1_norm:
             return True
     
     words1 = set(text1_norm.split())
     words2 = set(text2_norm.split())
@@ -86,83 +103,210 @@ def texts_are_similar(text1, text2, threshold=0.7):
     return False
 
 def get_time_slots(start_time, end_time, step_minutes):
     """Генерация временных слотов"""
     slots = []
     current = datetime.strptime(start_time, "%H:%M")
     end = datetime.strptime(end_time, "%H:%M")
     while current <= end:
         slots.append(current.strftime("%H:%M"))
         current += timedelta(minutes=step_minutes)
     return slots
 
 def parse_date_from_content(attr_value):
     """Извлечение даты из content='2026-02-28T00:00:00+03:00'"""
     if not attr_value:
         return None
     match = re.match(r'(\d{4}-\d{2}-\d{2})', attr_value)
     return match.group(1) if match else None
 
 def is_date_in_range(date_str, start_date, end_date):
     """Проверка попадания даты в диапазон"""
     if not date_str:
         return False
     return start_date <= date_str <= end_date
 
+def get_month_range_from_input():
+    """
+    Запрашивает месяц у пользователя и возвращает диапазон дат (YYYY-MM-DD, YYYY-MM-DD).
+    Пустой ввод = текущий месяц.
+    """
+    now = datetime.now()
+    default_month = now.strftime("%Y-%m")
+    print(f"\nВведите месяц для парсинга в формате ГГГГ-ММ (Enter = {default_month}):")
+    user_month = input("> ").strip()
+
+    if not user_month:
+        user_month = default_month
+
+    try:
+        month_start = datetime.strptime(user_month, "%Y-%m")
+    except ValueError:
+        print(f"⚠ Некорректный формат '{user_month}'. Используется текущий месяц: {default_month}")
+        month_start = datetime.strptime(default_month, "%Y-%m")
+
+    if month_start.month == 12:
+        next_month_start = datetime(month_start.year + 1, 1, 1)
+    else:
+        next_month_start = datetime(month_start.year, month_start.month + 1, 1)
+
+    month_end = next_month_start - timedelta(days=1)
+    return month_start.strftime("%Y-%m-%d"), month_end.strftime("%Y-%m-%d")
+
+def get_test_news_limit(max_items):
+    """
+    Запрашивает лимит публикации для теста.
+    Enter = 2 новости, 0 = публиковать все.
+    """
+    default_limit = 2
+    print(f"\nСколько новостей публиковать для теста? (Enter = {default_limit}, 0 = все)")
+    raw = input("> ").strip()
+    if raw == "":
+        return min(default_limit, max_items)
+    try:
+        value = int(raw)
+        if value < 0:
+            print("⚠ Отрицательное значение недопустимо. Используется 2.")
+            return min(default_limit, max_items)
+        if value == 0:
+            return max_items
+        return min(value, max_items)
+    except ValueError:
+        print("⚠ Некорректный ввод. Используется 2.")
+        return min(default_limit, max_items)
+
 def download_photo_from_page(driver, news_link, base_url, save_folder, news_id):
     """Скачивание фото в максимальном разрешении со страницы новости"""
     try:
         driver.get(news_link)
         time.sleep(3)
         soup = BeautifulSoup(driver.page_source, 'lxml')
         
         # Ищем в div.field-name-body
         content = soup.find('div', class_='field-name-body')
         if content:
             img = content.find('img', class_='img-responsive')
             if img:
                 src = img.get('src')
                 if src:
                     if src.startswith('/'):
                         src = base_url + src
                     src = src.replace('  ', '').strip()
                     return _save_image(src, save_folder, news_id)
         
         # Ищем по id="fancybox..."
         fancy = soup.find('a', id=re.compile(r'^fancybox\d+'))
         if fancy:
             href = fancy.get('href')
             if href:
                 if href.startswith('/'):
                     href = base_url + href
                 href = href.replace('  ', '').strip()
                 return _save_image(href, save_folder, news_id)
                 
     except Exception as e:
         print(f"  ⚠ Ошибка загрузки фото: {e}")
     return None
 
+def login_to_target(driver, login_url, login, password):
+    """Автоматическая авторизация на целевом сайте."""
+    print(f"\n[2/6] Авторизация на lubernet.ru...")
+    driver.get(login_url)
+
+    wait = WebDriverWait(driver, 15)
+    login_selectors = [
+        (By.NAME, "email"),
+        (By.NAME, "login"),
+        (By.NAME, "username"),
+        (By.CSS_SELECTOR, "input[type='email']"),
+        (By.CSS_SELECTOR, "input[type='text']"),
+    ]
+    password_selectors = [
+        (By.NAME, "password"),
+        (By.CSS_SELECTOR, "input[type='password']"),
+    ]
+    submit_selectors = [
+        (By.CSS_SELECTOR, "button[type='submit']"),
+        (By.CSS_SELECTOR, "input[type='submit']"),
+        (By.CSS_SELECTOR, ".btn_green"),
+    ]
+
+    login_input = None
+    for by, selector in login_selectors:
+        elements = driver.find_elements(by, selector)
+        visible = [el for el in elements if el.is_displayed() and el.is_enabled()]
+        if visible:
+            login_input = visible[0]
+            break
+
+    password_input = None
+    for by, selector in password_selectors:
+        elements = driver.find_elements(by, selector)
+        visible = [el for el in elements if el.is_displayed() and el.is_enabled()]
+        if visible:
+            password_input = visible[0]
+            break
+
+    if not login_input or not password_input:
+        raise RuntimeError("Не удалось найти поля логина/пароля на странице авторизации")
+
+    login_input.clear()
+    login_input.send_keys(login)
+    password_input.clear()
+    password_input.send_keys(password)
+
+    submitted = False
+    for by, selector in submit_selectors:
+        elements = driver.find_elements(by, selector)
+        visible = [el for el in elements if el.is_displayed() and el.is_enabled()]
+        if visible:
+            visible[0].click()
+            submitted = True
+            break
+
+    if not submitted:
+        password_input.send_keys(u"\ue007")  # Enter
+
+    time.sleep(3)
+    wait.until(lambda d: "/login" not in d.current_url.lower())
+    print("✓ Авторизация выполнена автоматически")
+
+def ensure_credentials():
+    """Проверка/запрос учетных данных, если они не заданы."""
+    login = CONFIG.get('LOGIN', '').strip()
+    password = CONFIG.get('PASSWORD', '').strip()
+
+    if not login or "ваш_логин" in login:
+        print("\nВведите логин lubernet.ru:")
+        login = input("> ").strip()
+    if not password or "ваш_пароль" in password:
+        print("Введите пароль lubernet.ru:")
+        password = input("> ").strip()
+
+    CONFIG['LOGIN'] = login
+    CONFIG['PASSWORD'] = password
+
 def _save_image(url, save_folder, news_id):
     """Сохранение изображения"""
     try:
         headers = {'User-Agent': 'Mozilla/5.0'}
         r = requests.get(url, timeout=20, headers=headers)
         if r.status_code == 200:
             ct = r.headers.get('Content-Type', '')
             ext = '.png' if 'png' in ct else '.jpg'
             filename = f"news_{news_id}_{int(time.time())}{ext}"
             path = os.path.join(save_folder, filename)
             with open(path, 'wb') as f:
                 f.write(r.content)
             print(f"  ✓ Фото: {filename} ({os.path.getsize(path)} байт)")
             return path
     except Exception as e:
         print(f"  ⚠ Ошибка сохранения: {e}")
     return None
 
 def get_all_titles_from_target(driver, target_list, max_pages=22):
     """
     ✅ ПОЛУЧЕНИЕ ЗАГОЛОВКОВ С lubernet.ru (только 22 страницы)
     """
     print(f"  → Сканирование lubernet.ru (страниц 1-{max_pages})...")
     all_titles = []
     
@@ -170,53 +314,51 @@ def get_all_titles_from_target(driver, target_list, max_pages=22):
         try:
             # Формируем URL с пагинацией для lubernet.ru
             url = target_list if page == 1 else f"{target_list}&page={page-1}"
             driver.get(url)
             time.sleep(2)
             
             soup = BeautifulSoup(driver.page_source, 'lxml')
             
             # Ищем таблицу с новостями
             table = soup.find('table', width='100%', border='0')
             if not table:
                 continue
             
             # Ищем строки с новостями
             rows = table.find_all('tr', onmouseover=True)
             if not rows:
                 rows = table.find_all('tr')[2:]  # Пропускаем заголовок
             
             for row in rows:
                 title_link = row.find('a', href=re.compile(r'edit=\d+'))
                 if title_link:
                     title = clean(title_link.get_text())
                     if title and len(title) > 10:
                         all_titles.append(normalize_text(title))
             
-            # Прогресс
-            if page % 5 == 0:
-                print(f"    ✓ Обработано {page}/{max_pages} страниц, найдено {len(all_titles)} заголовков")
+            show_progress("    lubernet.ru", page, max_pages)
                 
         except Exception as e:
             print(f"    ⚠ Ошибка страницы {page}: {e}")
             continue
     
     print(f"  ✓ Найдено {len(all_titles)} заголовков на lubernet.ru (22 страницы)")
     return set(all_titles)
 
 def get_news_from_source(driver, source_url, source_base, date_start, date_end, max_pages=22):
     """Получение новостей с люберцы.рф (с фильтром по дате)"""
     print(f"  → Сканирование люберцы.рф (страниц 0-{max_pages-1})...")
     news_items = []
     
     for page in range(max_pages):
         try:
             url = source_url if page == 0 else f"{source_url}?page={page}"
             driver.get(url)
             time.sleep(2)
             
             soup = BeautifulSoup(driver.page_source, 'lxml')
             content = soup.find('div', class_='view-content')
             if not content:
                 continue
             
             for item in content.find_all('div', recursive=False):
@@ -238,247 +380,356 @@ def get_news_from_source(driver, source_url, source_base, date_start, date_end,
                             # Анонс: первое предложение до точки
                             if body_span:
                                 body_text = clean(body_span.get_text())
                                 anonse = body_text.split('.')[0].strip() + '.' if body_text else title[:200]
                             else:
                                 anonse = title[:200]
                             
                             link = link_el['href'] if link_el else ""
                             if link and not link.startswith('http'):
                                 link = source_base + link
                             
                             img_src = ""
                             if img_el:
                                 src = img_el.get('src')
                                 if src and not src.startswith('http'):
                                     img_src = source_base + src
                             
                             news_items.append({
                                 'title': title,
                                 'anonse': anonse[:500],
                                 'link': link,
                                 'date': news_date,
                                 'image': img_src,
                                 'element': item
                             })
-            
+            show_progress("    люберцы.рф", page + 1, max_pages)
         except Exception as e:
             print(f"    ⚠ Ошибка страницы {page}: {e}")
             continue
     
     print(f"  ✓ Найдено {len(news_items)} новостей за {date_start} - {date_end}")
     return news_items
 
+def _make_absolute(url, base):
+    if not url:
+        return ""
+    if url.startswith('http'):
+        return url
+    if url.startswith('/'):
+        return base + url
+    return f"{base}/{url}"
+
+def _extract_iso_date(value):
+    if not value:
+        return None
+    m = re.search(r'(\d{4}-\d{2}-\d{2})', value)
+    return m.group(1) if m else None
+
+def get_news_from_regions(driver, regions_url, regions_base, date_start, date_end, max_pages=10):
+    """Получение новостей с regions.ru/lyubertsy/news (с фильтром по дате)."""
+    print(f"  → Сканирование regions.ru (до {max_pages} страниц)...")
+    news_items = []
+    seen_links = set()
+
+    for page in range(1, max_pages + 1):
+        try:
+            url = regions_url if page == 1 else f"{regions_url}?PAGEN_1={page}"
+            driver.get(url)
+            time.sleep(2)
+            soup = BeautifulSoup(driver.page_source, 'lxml')
+
+            links = soup.select("a[href*='/news/']")
+            for a in links:
+                href = a.get('href', '').strip()
+                title = clean(a.get_text())
+                if not href or len(title) < 10:
+                    continue
+
+                link = _make_absolute(href, regions_base)
+                if link in seen_links:
+                    continue
+
+                card = a.find_parent(['article', 'div', 'li']) or a
+                date_raw = ""
+
+                dt_node = card.select_one("time[datetime], [itemprop='datePublished'][content]")
+                if dt_node:
+                    date_raw = dt_node.get('datetime') or dt_node.get('content') or dt_node.get_text(" ", strip=True)
+                if not date_raw:
+                    text_blob = card.get_text(" ", strip=True)
+                    date_raw = text_blob
+
+                news_date = _extract_iso_date(date_raw)
+                if not news_date or not is_date_in_range(news_date, date_start, date_end):
+                    continue
+
+                teaser_node = card.select_one("p, .announce, .anons, .preview, .desc")
+                anonse = clean(teaser_node.get_text()) if teaser_node else title
+
+                news_items.append({
+                    'title': title,
+                    'anonse': anonse[:500],
+                    'link': link,
+                    'date': news_date,
+                    'image': "",  # Для regions.ru переносим только текстовые новости (без фото)
+                    'source': 'regions'
+                })
+                seen_links.add(link)
+            show_progress("    regions.ru", page, max_pages)
+        except Exception as e:
+            print(f"    ⚠ Ошибка regions.ru страницы {page}: {e}")
+            continue
+
+    print(f"  ✓ regions.ru: найдено {len(news_items)} новостей за {date_start} - {date_end}")
+    return news_items
+
 def is_duplicate(title, existing_titles_set, threshold=0.7):
     """Проверка, есть ли заголовок в множестве существующих"""
     title_norm = normalize_text(title)
     
     # Быстрая проверка: точное совпадение
     if title_norm in existing_titles_set:
         return True
     
     # Медленная проверка: похожие заголовки
     for existing in existing_titles_set:
         if texts_are_similar(title_norm, existing, threshold):
             return True
     
     return False
 
 # ==================== ОСНОВНОЙ КОД ====================
 
 print("="*60)
 print("ЗАПУСК СКРИПТА")
 print("="*60)
 
 # Проверка путей
 for key, path in [('Chrome', CONFIG['CHROME_BROWSER']), ('ChromeDriver', CONFIG['CHROMEDRIVER_PATH'])]:
     if not os.path.exists(path):
         print(f"❌ {key} не найден: {path}")
         exit(1)
     print(f"✓ {key} найден")
 
 os.makedirs(CONFIG['PHOTOS_FOLDER'], exist_ok=True)
 print(f"✓ Папка для фото: {CONFIG['PHOTOS_FOLDER']}")
 
 time_slots = get_time_slots("08:00", "20:00", 30)
 print(f"✓ Временные слоты: {len(time_slots)} (08:00 - 20:00)")
 
+# Выбор месяца парсинга (по умолчанию текущий)
+parse_date_start, parse_date_end = get_month_range_from_input()
+print(f"✓ Выбран диапазон парсинга: {parse_date_start} - {parse_date_end}")
+ensure_credentials()
+
 # Запуск браузеров
 print(f"\n[1/6] Запуск браузеров...")
 opts = Options()
 opts.binary_location = CONFIG['CHROME_BROWSER']
 opts.add_argument("--start-maximized")
 opts.add_argument("--disable-blink-features=AutomationControlled")
 opts.add_argument("--no-sandbox")
 opts.add_argument("--disable-gpu")
+if CONFIG.get('HEADLESS'):
+    opts.add_argument("--headless=new")
 
 parser_driver = webdriver.Chrome(service=Service(CONFIG['CHROMEDRIVER_PATH']), options=opts)
 publisher_driver = webdriver.Chrome(service=Service(CONFIG['CHROMEDRIVER_PATH']), options=opts)
 print("✓ Браузеры запущены")
 
 # Авторизация
-print(f"\n[2/6] Авторизация на lubernet.ru...")
-publisher_driver.get(CONFIG['TARGET_LOGIN'])
-time.sleep(3)
-print("→ Войдите вручную, затем нажмите Enter...")
-input()
-print("✓ Авторизация")
+login_to_target(
+    publisher_driver,
+    CONFIG['TARGET_LOGIN'],
+    CONFIG['LOGIN'],
+    CONFIG['PASSWORD']
+)
 
 # ✅ ШАГ 1: Сканируем lubernet.ru (только 22 страницы)
 print(f"\n[3/6] Сканирование lubernet.ru на дубликаты (22 страницы)...")
 existing_titles = get_all_titles_from_target(
     publisher_driver, 
     CONFIG['TARGET_LIST'], 
     CONFIG['MAX_TARGET_PAGES']  # ✅ Теперь только 22 страницы
 )
 
-# ✅ ШАГ 2: Получаем новости с люберцы.рф за нужный период
-print(f"\n[4/6] Получение новостей с люберцы.рф за {CONFIG['DATE_START']} - {CONFIG['DATE_END']}...")
-source_news = get_news_from_source(
+# ✅ ШАГ 2: Получаем новости с источников за нужный период
+print(f"\n[4/6] Получение новостей с источников за {parse_date_start} - {parse_date_end}...")
+source_news_lyubertsy = get_news_from_source(
     parser_driver,
     CONFIG['SOURCE_URL'],
     CONFIG['SOURCE_BASE'],
-    CONFIG['DATE_START'],
-    CONFIG['DATE_END'],
+    parse_date_start,
+    parse_date_end,
     CONFIG['MAX_SOURCE_PAGES']
 )
+source_news_regions = get_news_from_regions(
+    parser_driver,
+    CONFIG['REGIONS_URL'],
+    CONFIG['REGIONS_BASE'],
+    parse_date_start,
+    parse_date_end,
+    10
+)
+source_news = source_news_lyubertsy + source_news_regions
 
 # ✅ ШАГ 3: Фильтрация дубликатов
 print(f"\n[5/6] Фильтрация дубликатов...")
 unique_news = []
 duplicates_count = 0
 
 for news in source_news:
     title = news['title']
     
     if is_duplicate(title, existing_titles):
         duplicates_count += 1
         print(f"  ⏭ Пропущено (дубликат): {title[:60]}...")
     else:
         unique_news.append(news)
         print(f"  ✓ Уникальная: {title[:60]}...")
 
 print(f"\n📊 Статистика:")
-print(f"   Всего найдено на источнике: {len(source_news)}")
+print(f"   Всего найдено на источниках: {len(source_news)}")
+print(f"   люберцы.рф: {len(source_news_lyubertsy)}")
+print(f"   regions.ru: {len(source_news_regions)}")
 print(f"   Уникальных: {len(unique_news)}")
 print(f"   Дубликатов: {duplicates_count}")
 
 if not unique_news:
     print("\n⚠ НЕТ УНИКАЛЬНЫХ НОВОСТЕЙ ДЛЯ ПУБЛИКАЦИИ!")
     parser_driver.quit()
     publisher_driver.quit()
     exit(0)
 
+test_news_limit = get_test_news_limit(len(unique_news))
+print(f"✓ Лимит публикации в этом запуске: {test_news_limit}")
+unique_news = unique_news[:test_news_limit]
+
 # ✅ ШАГ 4: Загрузка полных текстов
 print(f"\n📥 Загрузка полных текстов...")
 for i, news in enumerate(unique_news, 1):
     if news['link']:
         try:
             parser_driver.get(news['link'])
             time.sleep(2)
             s2 = BeautifulSoup(parser_driver.page_source, 'lxml')
             content_full = s2.find('div', class_='field-name-body')
+            if not content_full:
+                content_full = (
+                    s2.find('article')
+                    or s2.find('div', class_=re.compile(r'(content|article|text|body)'))
+                )
             if content_full:
                 for x in content_full(['script', 'style']):
                     x.decompose()
                 news['full_text'] = clean(content_full.get_text('\n')[:10000])
                 print(f"  [{i}/{len(unique_news)}] ✓ Текст ({len(news['full_text'])} симв.)")
         except Exception as e:
             print(f"  [{i}/{len(unique_news)}] ⚠ Ошибка: {e}")
+    show_progress("    Загрузка текстов", i, len(unique_news))
+
+# Стабильный порядок публикации: сначала ранние даты
+unique_news.sort(key=lambda x: (x.get('date', ''), x.get('title', '')))
 
 # ✅ ШАГ 5: Публикация
 published = 0
-slot_index = 0
 used_datetimes = set()
+date_slot_indices = {}
 
 print(f"\n[6/6] Публикация новостей...")
+total_to_publish = len(unique_news)
 
-for news_data in unique_news:
-    if slot_index >= len(time_slots):
-        print(f"⚠ Закончились временные слоты")
-        break
-    
+for item_index, news_data in enumerate(unique_news, 1):
     current_date = news_data['date']
-    
+
+    # Временные слоты распределяются отдельно для каждой даты
+    slot_index = date_slot_indices.get(current_date, 0)
+
     while slot_index < len(time_slots):
         current_time = time_slots[slot_index]
         datetime_str = f"{current_date} {current_time}:00"
-        
+
         if datetime_str in used_datetimes:
             slot_index += 1
             continue
         break
-    
+
     if slot_index >= len(time_slots):
-        break
-    
+        print(f"⚠ Для даты {current_date} закончились временные слоты (08:00-20:00)")
+        continue
+
     current_time = time_slots[slot_index]
     datetime_str = f"{current_date} {current_time}:00"
     
     title = news_data['title']
     anonse = news_data['anonse']
     full_text = news_data.get('full_text', '')
     img_url = news_data['image']
+    source_name = news_data.get('source', 'lyubertsy')
     
     print(f"\n[{published+1}] {title[:60]}...")
     print(f"    Дата новости: {news_data['date']}")
     print(f"    Публикация: {datetime_str}")
     
-    # Скачиваем фото
+    # Скачиваем фото (для regions.ru фото отключены)
     photo_path = None
+    if source_name == 'regions':
+        img_url = ""
+        print("  → Источник regions.ru: публикация только текста (без фото)")
     
     # 1. Поиск в локальной папке
     title_lower = title.lower()
     title_words = re.findall(r'[а-яёa-z0-9]+', title_lower)
     for ext in ['*.jpg', '*.jpeg', '*.png', '*.gif', '*.webp']:
         for photo in glob.glob(os.path.join(CONFIG['PHOTOS_FOLDER'], ext)):
             photo_name = os.path.basename(photo).lower()
             if any(len(w) > 3 and w in photo_name for w in title_words):
                 photo_path = photo
                 print(f"  ✓ Фото из папки: {os.path.basename(photo)}")
                 break
         if photo_path:
             break
     
     # 2. Скачивание с сайта
     if not photo_path and img_url:
         try:
             max_url = img_url.split('?')[0]
             max_url = re.sub(r'/styles/[^/]+/public/', '/', max_url)
             if max_url.startswith('/'):
                 max_url = CONFIG['SOURCE_BASE'] + max_url
             
             r = requests.get(max_url, timeout=20, headers={'User-Agent': 'Mozilla/5.0'})
             if r.status_code == 200:
                 ext = '.png' if 'png' in r.headers.get('Content-Type', '') else '.jpg'
                 filename = f"news_{published+1}_{int(time.time())}{ext}"
                 photo_path = os.path.join(CONFIG['PHOTOS_FOLDER'], filename)
                 with open(photo_path, 'wb') as f:
                     f.write(r.content)
                 print(f"  ✓ Скачано фото: {filename}")
-        except:
-            pass
+        except Exception as e:
+            print(f"  ⚠ Не удалось скачать фото с превью: {e}")
     
     # 3. Со страницы новости
     if not photo_path and news_data['link']:
         photo_path = download_photo_from_page(
             parser_driver, news_data['link'],
             CONFIG['SOURCE_BASE'], CONFIG['PHOTOS_FOLDER'],
             published+1
         )
     
     # ПУБЛИКАЦИЯ
     try:
         publisher_driver.get(CONFIG['TARGET_ADD'])
         time.sleep(3)
         
         # Заголовок
         f = WebDriverWait(publisher_driver, 10).until(EC.presence_of_element_located((By.NAME, "header")))
         f.clear()
         f.send_keys(title[:200])
         print("  ✓ Заголовок")
         
         # Дата
         f = publisher_driver.find_element(By.NAME, "data")
         f.clear()
         f.send_keys(datetime_str)
         print(f"  ✓ Дата: {datetime_str}")
@@ -531,50 +782,52 @@ for news_data in unique_news:
         # Снять "Скрыть"
         try:
             cb = publisher_driver.find_element(By.ID, "is_hidden")
             if cb.is_selected():
                 publisher_driver.execute_script("arguments[0].click();", cb)
                 print("  ✓ СНЯТА ГАЛОЧКА 'СКРЫТЬ'")
         except:
             pass
         
         # Чекбоксы
         for cid in ['rss_enabled', 'comments_enabled']:
             try:
                 cb = publisher_driver.find_element(By.ID, cid)
                 if not cb.is_selected():
                     cb.click()
             except:
                 pass
         
         # Сохранить
         btn = publisher_driver.find_element(By.CSS_SELECTOR, "input[type='submit'].btn_green")
         btn.click()
         time.sleep(5)
         
         print("  ✓ Опубликовано!")
         published += 1
-        slot_index += 1
+        date_slot_indices[current_date] = slot_index + 1
         used_datetimes.add(datetime_str)
         
         # Добавляем в множество опубликованных
         existing_titles.add(normalize_text(title))
         
     except Exception as e:
         print(f"  ❌ Ошибка: {e}")
     
+    show_progress("    Публикация", item_index, total_to_publish)
+    
     if published < len(unique_news):
         for i in range(CONFIG['DELAY'], 0, -1):
             print(f"\r    ⏳ {i} сек...  ", end='', flush=True)
             time.sleep(1)
         print()
 
 print(f"\n{'='*60}")
 print(f"✅ ЗАВЕРШЕНО!")
 print(f"   Опубликовано: {published}")
 print(f"   Пропущено дубликатов: {duplicates_count}")
 print(f"{'='*60}")
 
 parser_driver.quit()
 publisher_driver.quit()
 print("✓ Браузеры закрыты")
-input("\nНажмите Enter для выхода...")
\ No newline at end of file
+input("\nНажмите Enter для выхода...")
