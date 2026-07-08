Инструкция по деплою
1. Выбор хостинга
Для бота с SQLite нужен VPS (виртуальный сервер) — облачные платформы типа Render/Railway не подходят, так как там файловая система не постоянная и база будет теряться при перезапуске.

Подойдут: Timeweb Cloud, Selectel, Hetzner, DigitalOcean. Минимальный тариф (1 CPU, 1GB RAM) — достаточно.

ОС: Ubuntu 22.04 LTS.

2. Подготовка сервера
Подключитесь по SSH и выполните:


# Обновить систему
sudo apt update && sudo apt upgrade -y

# Установить Python 3.11+
sudo apt install python3.11 python3.11-venv python3-pip git -y
3. Загрузка файлов
Вариант А — через Git (рекомендуется):


# На сервере
git clone <ссылка-на-ваш-репозиторий> /opt/demo_bot
cd /opt/demo_bot
Вариант Б — через SFTP (FileZilla или WinSCP):

Скопируйте всю папку проекта на сервер в /opt/demo_bot
Не копируйте salon.db, .env, __pycache__
4. Настройка окружения

cd /opt/demo_bot

# Создать виртуальное окружение
python3.11 -m venv venv
source venv/bin/activate

# Установить зависимости
pip install -r requirements.txt

# Создать .env из примера
cp .env.example .env
nano .env
В .env заполните реальные значения:


BOT_TOKEN=ваш_токен_от_BotFather
DB_PATH=./salon.db
ADMIN_CHAT_ID=-1001234567890
SALON_TZ=Europe/Moscow
DEMO_MODE=true
ADMIN_TG_ID=ваш_telegram_id
5. Инициализация базы данных

cd /opt/demo_bot
source venv/bin/activate
python seed.py
6. Автозапуск через systemd
Создайте файл службы:


sudo nano /etc/systemd/system/demo_bot.service
Содержимое:


[Unit]
Description=Demo Telegram Bot
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/demo_bot
ExecStart=/opt/demo_bot/venv/bin/python bot.py
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
Включите и запустите:


sudo systemctl daemon-reload
sudo systemctl enable demo_bot
sudo systemctl start demo_bot
7. Проверка работы

# Статус
sudo systemctl status demo_bot

# Логи в реальном времени
sudo journalctl -u demo_bot -f
8. Обновление бота в будущем

cd /opt/demo_bot
git pull                        # или загрузите файлы через SFTP заново
sudo systemctl restart demo_bot
Итоговый чеклист
Шаг	Что делаем
Сервер	VPS Ubuntu 22.04, Python 3.11
Файлы	Загрузить проект без .env и salon.db
.env	Создать вручную с реальными данными
БД	python seed.py
Автозапуск	systemctl enable demo_bot
Проверка	systemctl status demo_bot
