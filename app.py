import csv
import zipfile
from io import StringIO
import os
from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file
from flask_mysqldb import MySQL
from datetime import datetime, timedelta
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.units import inch

app = Flask(__name__)
app.secret_key = 'kunci_rahasia_sipinjam_2024'

# Konfigurasi Database
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''  # Kosongkan jika XAMPP default
app.config['MYSQL_DB'] = 'sipinjam_db'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

mysql = MySQL(app)

# Helper untuk menghitung notifikasi belum dibaca
@app.context_processor
def utility_processor():
    def get_notif_count():
        if 'logged_in' in session and session['user_type'] == 'guru':
            cursor = mysql.connection.cursor()
            cursor.execute("SELECT COUNT(*) as total FROM notifikasi WHERE id_guru=%s AND status='belum_dibaca'", (session['user_id'],))
            count = cursor.fetchone()['total']
            cursor.close()
            return count
        return 0
    return dict(get_notif_count=get_notif_count)

# Decorator Login
def login_required(f):
    from functools import wraps
    @wraps(f)
    def wrap(*args, **kwargs):
        if 'logged_in' in session:
            return f(*args, **kwargs)
        else:
            flash('Silakan login terlebih dahulu!', 'warning')
            return redirect(url_for('login'))
    return wrap

# 1. LOGIN
@app.route('/', methods=['GET', 'POST'])
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        nip = request.form['nip']
        password = request.form['password']
        user_type = request.form['user_type']
        
        cursor = mysql.connection.cursor()
        if user_type == 'guru':
            cursor.execute("SELECT * FROM guru WHERE nip = %s", (nip,))
        else:
            cursor.execute("SELECT * FROM petugas WHERE nip = %s", (nip,))
        
        user = cursor.fetchone()
        
                # Verifikasi password
        if user and user['password'] == password:
            session['logged_in'] = True
            
            # ✅ PERBAIKAN: Map user_type ke nama kolom ID yang benar
            if user_type == 'admin':
                session['user_id'] = user['id_petugas']
            else:
                session['user_id'] = user['id_guru']
                
            session['nip'] = user['nip']
            session['nama'] = user['nama']
            session['user_type'] = user_type  # tetap 'admin' atau 'guru' untuk kontrol menu
            
            flash(f'Selamat datang, {user["nama"]}!', 'success')
            return redirect(url_for('dashboard'))
        else:
            flash('NIP atau Password salah!', 'danger')
        cursor.close()
    return render_template('login.html')
# ROUTE REGISTER
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        user_type = request.form['user_type']
        nip = request.form['nip']
        nama = request.form['nama']
        password = request.form['password']
        
        cursor = mysql.connection.cursor()
        
        # Cek apakah NIP sudah ada di database
        if user_type == 'guru':
            cursor.execute("SELECT * FROM guru WHERE nip = %s", (nip,))
        else:
            cursor.execute("SELECT * FROM petugas WHERE nip = %s", (nip,))
            
        if cursor.fetchone():
            flash('NIP sudah terdaftar!', 'warning')
            cursor.close()
            return redirect(url_for('register'))
        
        # Simpan data baru (Plain Text Password)
        try:
            if user_type == 'guru':
                cursor.execute("INSERT INTO guru (nip, nama, password) VALUES (%s, %s, %s)", 
                               (nip, nama, password))
            else:
                cursor.execute("INSERT INTO petugas (nip, nama, password) VALUES (%s, %s, %s)", 
                               (nip, nama, password))
            
            mysql.connection.commit()
            flash('Registrasi berhasil! Silakan login.', 'success')
            return redirect(url_for('login'))
        except Exception as e:
            flash('Gagal mendaftar: ' + str(e), 'danger')
        finally:
            cursor.close()
            
    return render_template('register.html')

# 2. LOGOUT
@app.route('/logout')
def logout():
    session.clear()
    flash('Anda berhasil logout.', 'info')
    return redirect(url_for('login'))

# 3. DASHBOARD
@app.route('/dashboard')
@login_required
def dashboard():
    cursor = mysql.connection.cursor()
    data = {}
    
    if session['user_type'] == 'admin':
        cursor.execute("SELECT COUNT(*) as total FROM barang")
        data['total_barang'] = cursor.fetchone()['total']
        cursor.execute("SELECT COUNT(*) as total FROM peminjaman WHERE status='diajukan'")
        data['pending_approval'] = cursor.fetchone()['total']
        cursor.execute("SELECT COUNT(*) as total FROM peminjaman WHERE status='disetujui'")
        data['aktif_dipinjam'] = cursor.fetchone()['total']
    else:
        cursor.execute("SELECT COUNT(*) as total FROM peminjaman WHERE id_guru=%s", (session['user_id'],))
        data['total_pinjaman'] = cursor.fetchone()['total']
        cursor.execute("SELECT COUNT(*) as total FROM peminjaman WHERE id_guru=%s AND status='disetujui'", (session['user_id'],))
        data['sedang_dipinjam'] = cursor.fetchone()['total']

    cursor.close()
    return render_template('dashboard.html', **data)

# 4. DAFTAR BARANG
@app.route('/barang')
@login_required
def barang():
    cursor = mysql.connection.cursor()
    cursor.execute("SELECT * FROM barang ORDER BY nama_barang ASC")
    barang_list = cursor.fetchall()
    cursor.close()
    return render_template('barang.html', barang_list=barang_list)

# 5. FORM PEMINJAMAN (Guru)
@app.route('/peminjaman', methods=['GET', 'POST'])
@login_required
def peminjaman():
    if session['user_type'] != 'guru':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
    
    cursor = mysql.connection.cursor()
    
    if request.method == 'POST':
        id_barang = request.form['id_barang']
        tgl_pinjam = request.form['tgl_pinjam']
        tgl_kembali = request.form['tgl_kembali']
        jumlah = int(request.form['jumlah'])
        
        cursor.execute("SELECT jumlah FROM barang WHERE id_barang = %s", (id_barang,))
        barang = cursor.fetchone()
        
        if barang and barang['jumlah'] >= jumlah:
            tgl_jatuh = datetime.strptime(tgl_kembali, '%Y-%m-%d') + timedelta(days=7)
            cursor.execute("""
                INSERT INTO peminjaman (id_guru, id_barang, tgl_pinjam, tgl_kembali, tgl_jatuh_tempo, jumlah, status)
                VALUES (%s, %s, %s, %s, %s, %s, 'diajukan')
            """, (session['user_id'], id_barang, tgl_pinjam, tgl_kembali, tgl_jatuh.strftime('%Y-%m-%d'), jumlah))
            mysql.connection.commit()
            flash('Peminjaman berhasil diajukan! Menunggu persetujuan admin.', 'success')
            return redirect(url_for('riwayat'))
        else:
            flash('Stok barang tidak mencukupi!', 'danger')
    
    cursor.execute("SELECT * FROM barang WHERE jumlah > 0")
    barang_list = cursor.fetchall()
    cursor.close()
    return render_template('peminjaman.html', barang_list=barang_list)

# 6. RIWAYAT
@app.route('/riwayat')
@login_required
def riwayat():
    cursor = mysql.connection.cursor()
    if session['user_type'] == 'guru':
        query = "SELECT p.*, b.nama_barang FROM peminjaman p JOIN barang b ON p.id_barang = b.id_barang WHERE p.id_guru = %s ORDER BY p.tgl_pinjam DESC"
        cursor.execute(query, (session['user_id'],))
    else:
        query = "SELECT p.*, g.nama as nama_guru, b.nama_barang FROM peminjaman p JOIN guru g ON p.id_guru = g.id_guru JOIN barang b ON p.id_barang = b.id_barang ORDER BY p.tgl_pinjam DESC"
        cursor.execute(query)
        
    riwayat_list = cursor.fetchall()
    cursor.close()
    return render_template('riwayat.html', riwayat_list=riwayat_list)

# 7. PERSETUJUAN (Admin)
@app.route('/persetujuan')
@login_required
def persetujuan():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
    
    cursor = mysql.connection.cursor()
    cursor.execute("""
        SELECT p.*, g.nama as nama_guru, b.nama_barang, b.jumlah as stok_barang
        FROM peminjaman p JOIN guru g ON p.id_guru = g.id_guru JOIN barang b ON p.id_barang = b.id_barang 
        WHERE p.status = 'diajukan' ORDER BY p.tgl_pinjam ASC
    """)
    peminjaman_list = cursor.fetchall()
    cursor.close()
    return render_template('persetujuan.html', peminjaman_list=peminjaman_list)

# 8. PROSES APPROVE/REJECT
@app.route('/proses_peminjaman/<int:id>/<action>', methods=['POST'])
@login_required
def proses_peminjaman(id, action):
    if session['user_type'] != 'admin':
        return redirect(url_for('dashboard'))
    
    cursor = mysql.connection.cursor()
    if action == 'approve':
        cursor.execute("UPDATE peminjaman SET status='disetujui', id_petugas=%s WHERE id_peminjaman=%s", (session['user_id'], id))
        cursor.execute("UPDATE barang b JOIN peminjaman p ON b.id_barang = p.id_barang SET b.jumlah = b.jumlah - p.jumlah WHERE p.id_peminjaman = %s", (id,))
        flash('Peminjaman disetujui dan stok berkurang.', 'success')
    else:
        cursor.execute("UPDATE peminjaman SET status='ditolak' WHERE id_peminjaman=%s", (id,))
        flash('Peminjaman ditolak.', 'warning')
        
    mysql.connection.commit()
    cursor.close()
    return redirect(url_for('persetujuan'))

# 9. LAPORAN PDF (Admin)
@app.route('/laporan')
@login_required
def laporan():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
    
    bulan = int(request.args.get('bulan', datetime.now().month))
    tahun = int(request.args.get('tahun', datetime.now().year))
    
    # Jika ada parameter download, generate PDF
    if 'download' in request.args:
        print(f">>> GENERATING PDF untuk Bulan: {bulan}, Tahun: {tahun}")
        
        cursor = mysql.connection.cursor()
        
        # Query yang LEBIH DETAIL untuk debug
        query = """
            SELECT 
                p.id_peminjaman,
                p.tgl_pinjam,
                p.tgl_kembali,
                p.jumlah,
                p.status,
                g.nama as nama_guru,
                b.nama_barang
            FROM peminjaman p
            INNER JOIN guru g ON p.id_guru = g.id_guru
            INNER JOIN barang b ON p.id_barang = b.id_barang
            WHERE MONTH(p.tgl_pinjam) = %s AND YEAR(p.tgl_pinjam) = %s
            ORDER BY p.tgl_pinjam ASC
        """
        
        print(f">>> Query: {query}")
        print(f">>> Parameters: bulan={bulan}, tahun={tahun}")
        
        cursor.execute(query, (bulan, tahun))
        data = cursor.fetchall()
        
        print(f">>> Jumlah data ditemukan: {len(data)}")
        for row in data:
            print(f"   - {row['nama_guru']} meminjam {row['nama_barang']} pada {row['tgl_pinjam']}")
        
        cursor.close()
        
        # Generate PDF
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=30, bottomMargin=30)
        elements = []
        styles = getSampleStyleSheet()
        
        # Judul
        title_style = ParagraphStyle('Title', parent=styles['Heading1'], alignment=1, fontSize=16, textColor=colors.HexColor('#2d5a27'), spaceAfter=20)
        nama_bulan = ['Januari','Februari','Maret','April','Mei','Juni','Juli','Agustus','September','Oktober','November','Desember'][bulan-1]
        
        elements.append(Paragraph(f"LAPORAN PEMINJAMAN BARANG SEKOLAH", title_style))
        elements.append(Paragraph(f"Periode: {nama_bulan} {tahun}", styles['Normal']))
        elements.append(Spacer(1, 0.2*inch))
        
        # Header Tabel
        table_data = [['No', 'Tanggal Pinjam', 'Nama Guru', 'Barang', 'Jumlah', 'Status']]
        
        # Isi Data
        for i, item in enumerate(data, 1):
            tgl = item['tgl_pinjam'].strftime('%d/%m/%Y') if item['tgl_pinjam'] else '-'
            table_data.append([
                i, 
                tgl, 
                item['nama_guru'], 
                item['nama_barang'], 
                str(item['jumlah']), 
                item['status']
            ])
        
        # Jika tidak ada data
        if not data:
            table_data.append(['-', '-', 'Tidak ada data', '-', '-', '-'])
            print(">>> TIDAK ADA DATA dalam periode ini")
        
        # Buat Tabel
        table = Table(table_data, colWidths=[0.4*inch, 1.2*inch, 2*inch, 2*inch, 0.6*inch, 1*inch])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2d5a27')),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 9),
            ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8f9fa')])
        ]))
        
        elements.append(table)
        doc.build(elements)
        buffer.seek(0)
        
        print(">>> PDF BERHASIL dibuat dan dikirim")
        
        return send_file(
            buffer, 
            mimetype='application/pdf', 
            as_attachment=True, 
            download_name=f'Laporan_{nama_bulan}_{tahun}.pdf'
        )
    
    # Tampilkan halaman form
    return render_template('laporan.html', bulan=bulan, tahun=tahun)

# ================= KELOLA BARANG (KHUSUS ADMIN) =================

# 1. Tambah Barang
@app.route('/tambah_barang', methods=['GET', 'POST'])
@login_required
def tambah_barang():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
        
    if request.method == 'POST':
        nama = request.form['nama_barang']
        jumlah = int(request.form['jumlah'])
        kondisi = request.form['kondisi']
        
        cursor = mysql.connection.cursor()
        cursor.execute("INSERT INTO barang (nama_barang, jumlah, kondisi) VALUES (%s, %s, %s)", (nama, jumlah, kondisi))
        mysql.connection.commit()
        cursor.close()
        
        flash('✅ Barang berhasil ditambahkan!', 'success')
        return redirect(url_for('barang'))
        
    return render_template('tambah_barang.html')

# 2. Edit Barang
@app.route('/edit_barang/<int:id>', methods=['GET', 'POST'])
@login_required
def edit_barang(id):
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
        
    cursor = mysql.connection.cursor()
    
    if request.method == 'POST':
        nama = request.form['nama_barang']
        jumlah = int(request.form['jumlah'])
        kondisi = request.form['kondisi']
        
        cursor.execute("UPDATE barang SET nama_barang=%s, jumlah=%s, kondisi=%s WHERE id_barang=%s", (nama, jumlah, kondisi, id))
        mysql.connection.commit()
        cursor.close()
        
        flash('✅ Barang berhasil diperbarui!', 'success')
        return redirect(url_for('barang'))
        
    cursor.execute("SELECT * FROM barang WHERE id_barang = %s", (id,))
    barang = cursor.fetchone()
    cursor.close()
    return render_template('edit_barang.html', barang=barang)

# 3. Hapus Barang
@app.route('/hapus_barang/<int:id>', methods=['POST'])
@login_required
def hapus_barang(id):
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
        
    cursor = mysql.connection.cursor()
    cursor.execute("DELETE FROM barang WHERE id_barang = %s", (id,))
    mysql.connection.commit()
    cursor.close()
    
    flash('🗑️ Barang berhasil dihapus!', 'info')
    return redirect(url_for('barang'))

# ================= CETAK ARSIP & BACKUP (KHUSUS ADMIN) =================

@app.route('/arsip', methods=['GET', 'POST'])
@login_required
def arsip():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        start_date = request.form.get('start_date')
        end_date = request.form.get('end_date')
        status = request.form.get('status', 'all')

        cursor = mysql.connection.cursor()
        query = """
            SELECT p.tgl_pinjam, p.tgl_kembali, g.nama as nama_guru,
                   b.nama_barang, p.jumlah, p.status, p.created_at
            FROM peminjaman p
            JOIN guru g ON p.id_guru = g.id_guru
            JOIN barang b ON p.id_barang = b.id_barang
            WHERE 1=1
        """
        params = []
        if start_date:
            query += " AND p.tgl_pinjam >= %s"
            params.append(start_date)
        if end_date:
            query += " AND p.tgl_pinjam <= %s"
            params.append(end_date)
        if status != 'all':
            query += " AND p.status = %s"
            params.append(status)
        query += " ORDER BY p.tgl_pinjam DESC"
        
        cursor.execute(query, params)
        data = cursor.fetchall()
        cursor.close()

        # Generate PDF Arsip
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=20, leftMargin=20, topMargin=30, bottomMargin=30)
        elements = []
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle('Title', parent=styles['Heading1'], alignment=1, textColor=colors.HexColor('#2d5a27'), fontSize=16)

        elements.append(Paragraph("ARSIP PEMINJAMAN BARANG SARANA", title_style))
        elements.append(Paragraph(f"Periode: {start_date or 'Semua'} s/d {end_date or 'Semua'} | Filter: {status.upper()}", styles['Normal']))
        elements.append(Spacer(1, 0.2*inch))

        table_data = [['No', 'Tgl Pinjam', 'Tgl Kembali', 'Peminjam', 'Barang', 'Jml', 'Status', 'Waktu Input']]
        for i, row in enumerate(data, 1):
            table_data.append([
                i, row['tgl_pinjam'].strftime('%d/%m/%Y'), 
                row['tgl_kembali'].strftime('%d/%m/%Y') if row['tgl_kembali'] else '-',
                row['nama_guru'], row['nama_barang'], row['jumlah'], 
                row['status'], row['created_at'].strftime('%d/%m/%Y %H:%M')
            ])

        table = Table(table_data, colWidths=[0.4, 0.9, 0.9, 1.3, 1.3, 0.5, 0.8, 1.1])
        table.setStyle(TableStyle([
            ('BACKGROUND', (0,0), (-1,0), colors.HexColor('#2d5a27')),
            ('TEXTCOLOR', (0,0), (-1,0), colors.whitesmoke),
            ('ALIGN', (0,0), (-1,-1), 'CENTER'),
            ('FONTNAME', (0,0), (-1,0), 'Helvetica-Bold'),
            ('FONTSIZE', (0,0), (-1,-1), 8),
            ('GRID', (0,0), (-1,-1), 0.5, colors.grey),
            ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor('#f8f9fa')]),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE')
        ]))
        elements.append(table)
        doc.build(elements)
        buffer.seek(0)
        return send_file(buffer, as_attachment=True, download_name=f'Arsip_SiPinjam.pdf', mimetype='application/pdf')

    return render_template('arsip.html')

@app.route('/backup')
@login_required
def backup_data():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))

    cursor = mysql.connection.cursor()
    tables = ['petugas', 'guru', 'barang', 'peminjaman']
    zip_buffer = BytesIO()

    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
        for table in tables:
            cursor.execute(f"SELECT * FROM {table}")
            rows = cursor.fetchall()
            if not rows: continue
            
            cols = rows[0].keys()
            csv_buffer = StringIO()
            writer = csv.writer(csv_buffer)
            writer.writerow(cols)
            for row in rows:
                # Konversi semua data ke string agar aman di CSV
                writer.writerow([str(val) for val in row.values()])
            zf.writestr(f'{table}.csv', csv_buffer.getvalue())

    cursor.close()
    zip_buffer.seek(0)
    return send_file(zip_buffer, as_attachment=True, download_name='Backup_Database_SiPinjam.zip', mimetype='application/zip')

# ================= PENGEMBALIAN BARANG (KHUSUS ADMIN) =================

@app.route('/pengembalian', methods=['GET', 'POST']) # WAJIB ada methods=['GET', 'POST']
@login_required
def pengembalian():
    # Hapus pengecekan user_type yang ketat tadi
    # if session['user_type'] != 'guru': ... (Hapus baris ini)
    
    cursor = mysql.connection.cursor()
    
    if request.method == 'POST':
        id_peminjaman = request.form['id_peminjaman']
        
        # Update status jadi menunggu pengembalian
        cursor.execute("UPDATE peminjaman SET status='menunggu_pengembalian' WHERE id_peminjaman=%s AND id_guru=%s", 
                       (id_peminjaman, session['user_id']))
        mysql.connection.commit()
        
        # INI PESAN YANG AKAN MUNCUL
        flash('Ajukan pengembalian berhasil! Menunggu persetujuan admin.', 'success')
        
        return redirect(url_for('pengembalian'))
    
    # Tampilkan data peminjaman yang statusnya 'disetujui' saja
    cursor.execute("""
        SELECT p.*, b.nama_barang 
        FROM peminjaman p 
        JOIN barang b ON p.id_barang = b.id_barang 
        WHERE p.id_guru = %s AND p.status = 'disetujui'
    """, (session['user_id'],))
    data_pinjam = cursor.fetchall()
    cursor.close()
    
    return render_template('pengembalian.html', data_pinjam=data_pinjam)

@app.route('/verifikasi_pengembalian')
@login_required
def verifikasi_pengembalian():
    if session['user_type'] != 'admin':
        flash('Akses ditolak!', 'danger')
        return redirect(url_for('dashboard'))
    
    cursor = mysql.connection.cursor()
    # PERBAIKAN: Gunakan p.created_at atau p.id_peminjaman sebagai pengganti p.updated_at
    cursor.execute("""
        SELECT p.*, g.nama as nama_guru, b.nama_barang 
        FROM peminjaman p
        JOIN guru g ON p.id_guru = g.id_guru
        JOIN barang b ON p.id_barang = b.id_barang
        WHERE p.status = 'menunggu_pengembalian'
        ORDER BY p.id_peminjaman DESC
    """)
    pending_returns = cursor.fetchall()
    cursor.close()
    
    return render_template('verifikasi_pengembalian.html', pending_returns=pending_returns)

# Route untuk memproses tombol "Setujui & Tambah Stok"
@app.route('/proses_verifikasi_pengembalian/<int:id>', methods=['POST'])
@login_required
def proses_verifikasi_pengembalian(id):
    if session['user_type'] != 'admin':
        return redirect(url_for('dashboard'))
    
    cursor = mysql.connection.cursor()
    
    # 1. Ambil ID Guru yang meminjam (untuk dikirim notifikasi)
    cursor.execute("SELECT id_guru FROM peminjaman WHERE id_peminjaman=%s", (id,))
    data_pinjam = cursor.fetchone()
    id_guru_target = data_pinjam['id_guru']
    
    # 2. Ubah status jadi dikembalikan
    cursor.execute("UPDATE peminjaman SET status='dikembalikan' WHERE id_peminjaman=%s", (id,))
    
    # 3. Tambah stok barang kembali
    cursor.execute("""
        UPDATE barang b JOIN peminjaman p ON b.id_barang = p.id_barang 
        SET b.jumlah = b.jumlah + p.jumlah WHERE p.id_peminjaman = %s
    """, (id,))

    # 4. ✅ SIMPAN NOTIFIKASI KE DATABASE
    cursor.execute("""
        INSERT INTO notifikasi (id_guru, pesan, status) 
        VALUES (%s, %s, 'belum_dibaca')
    """, (id_guru_target, "Pengembalian barang Anda telah DISETUJUI oleh Admin."))
    
    mysql.connection.commit()
    cursor.close()
    
    flash('✅ Pengembalian disetujui! Stok barang telah diperbarui.', 'success')
    return redirect(url_for('verifikasi_pengembalian'))

if __name__ == '__main__':
    app.run(debug=True)