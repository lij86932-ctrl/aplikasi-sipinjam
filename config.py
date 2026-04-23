import os

class Config:
    # Kunci rahasia untuk keamanan sesi login
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'kunci-rahasia-sipinjam-2024'
    
    # Konfigurasi Koneksi Database
    MYSQL_HOST = 'localhost'
    MYSQL_USER = 'root'
    MYSQL_PASSWORD = ''  # Kosongkan jika password root MySQL kamu kosong (default XAMPP)
    MYSQL_DB = 'sipinjam_db'
    MYSQL_CURSORCLASS = 'DictCursor'