# -*- coding: utf-8 -*-
"""
Sistem pemantauan volume nira dengan prediksi ANFIS, dashboard real-time,
notifikasi Telegram, dan integrasi Blynk.
"""

import os
import sys
import joblib
import requests
import numpy as np
from flask import Flask, request, jsonify, render_template_string
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
    WIB = ZoneInfo("Asia/Jakarta")
except Exception:
    WIB = timezone(timedelta(hours=7))

app = Flask(__name__)

# ========================================================
# KONFIGURASI
# ========================================================
BLYNK_AUTH_TOKEN = os.getenv("BLYNK_AUTH_TOKEN", "iQzz4E6ABVj5obYjRrIwz4wlWkmHGjfd")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8767838621:AAHWZbaae8bgf3MOS5hZauYDCz84DnxxFw4")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "8178380257")

KECEPATAN_ALIRAN_TETAP = 1.12

# ========================================================
# CLASS MODEL UNTUK LOAD PICKLE ANFIS
# ========================================================
class ANFIS_Smart_Bumbung:
    def __init__(self):
        self.premis_input1 = None
        self.premis_input2 = None
        self.konsekuen = None

import __main__
__main__.ANFIS_Smart_Bumbung = ANFIS_Smart_Bumbung
sys.modules[__name__].ANFIS_Smart_Bumbung = ANFIS_Smart_Bumbung

# ========================================================
# LOAD MODEL ANFIS
# ========================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
model_path = os.path.join(BASE_DIR, 'model_anfis_murni.pkl')
scaler_x_path = os.path.join(BASE_DIR, 'scaler_X.pkl')
scaler_y_path = os.path.join(BASE_DIR, 'scaler_Y.pkl')

model = None
scaler_X = None
scaler_Y = None
model_error_msg = ""

try:
    model = joblib.load(model_path)
    print("✅ Model ANFIS berhasil di-load!")
except Exception as e:
    model_error_msg = str(e)
    print(f"⚠️ Model ANFIS gagal di-load: {e}")

try:
    scaler_X = joblib.load(scaler_x_path)
    scaler_Y = joblib.load(scaler_y_path)
    print("✅ Scaler berhasil di-load!")
except Exception as e:
    print(f"⚠️ Scaler gagal di-load: {e}")

# ========================================================
# FUNGSI BANTUAN WAKTU
# ========================================================
def sekarang_wib():
    return datetime.now(WIB)

def format_durasi_jam_menit(menit):
    if menit is None:
        return "Model ANFIS belum terbaca"
    total = max(0.0, float(menit))
    if total <= 0.0:
        return "0 menit (sudah penuh)"
    menit_bulat = int(round(total))
    jam = menit_bulat // 60
    sisa_menit = menit_bulat % 60
    if jam == 0:
        return f"{sisa_menit} menit lagi ({total:.1f} menit)"
    if sisa_menit == 0:
        return f"{jam} jam lagi ({total:.1f} menit)"
    return f"{jam} jam {sisa_menit} menit lagi ({total:.1f} menit)"

def hitung_jam_selesai(menit, waktu_sekarang=None):
    if menit is None:
        return "-"
    total = max(0.0, float(menit))
    if total <= 0.0:
        return "Sekarang"
    acuan = waktu_sekarang or sekarang_wib()
    target = acuan + timedelta(minutes=total)
    return target.strftime("%H:%M WIB")

# ========================================================
# GLOBAL STATE
# ========================================================
data_dashboard = {
    "nira": 0.0,
    "waktu": "0.0",
    "estimasi_detail": "Menunggu data...",
    "jam_penuh": "-",
    "rssi": 0,
    "kecepatan": KECEPATAN_ALIRAN_TETAP,
    "status": "Menunggu Data",
    "status_pengisian": "Menunggu...",
    "last_update": "-",
    "total_data": 0,
    "anfis_aktif": model is not None
}

history_data = {
    "volume": [],
    "waktu": [],
    "kecepatan": [],
    "rssi": [],
    "timestamp": []
}

status_alert_terakhir = 0
MAX_HISTORY = 100

# ========================================================
# FUNGSI INFERENSI ANFIS MURNI (TANPA RUMUS MANUAL)
# ========================================================
def hitung_anfis(volume, kecepatan=KECEPATAN_ALIRAN_TETAP):
    """
    Menghitung estimasi waktu penuh langsung dari model ANFIS yang sudah dilatih.
    """
    if volume >= 100.0:
        return 0.0

    if model is None:
        raise RuntimeError(f"Model ANFIS belum termuat: {model_error_msg}")

    kecepatan_input = float(kecepatan) if kecepatan and kecepatan > 0 else KECEPATAN_ALIRAN_TETAP
    X_input = np.array([[float(volume), kecepatan_input]], dtype=float)

    if scaler_X is not None and scaler_Y is not None:
        X_scaled = scaler_X.transform(X_input)
        pred_scaled = model.predict(X_scaled)
        pred_actual = scaler_Y.inverse_transform(
            np.asarray(pred_scaled).reshape(-1, 1)
        ).flatten()[0]
    else:
        pred_scaled = model.predict(X_input)
        pred_actual = np.asarray(pred_scaled).flatten()[0]

    return max(0.0, float(pred_actual))

# ========================================================
# FUNGSI BLYNK & TELEGRAM
# ========================================================
def update_blynk(pin, value):
    if not BLYNK_AUTH_TOKEN:
        return
    url = f"https://sgp1.blynk.cloud/external/api/update?token={BLYNK_AUTH_TOKEN}&{pin.upper()}={value}"
    try:
        requests.get(url, timeout=5)
    except Exception:
        pass

def kirim_telegram(pesan):
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(
            url,
            json={
                "chat_id": TELEGRAM_CHAT_ID,
                "text": pesan,
                "parse_mode": "Markdown"
            },
            timeout=5
        )
    except Exception:
        pass

# ========================================================
# DASHBOARD HTML
# ========================================================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🌴 Sistem Pemantauan Nira</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        @keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.5; } }
        .pulse-dot { animation: pulse 1.5s ease-in-out infinite; }
        .card-hover:hover { transform: translateY(-4px); box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1); }
        .transition-card { transition: all 0.3s ease; }
        .bg-gradient-main { background: linear-gradient(135deg, #1e3a5f 0%, #2d6a9f 100%); }
        .bg-gradient-card { background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%); }
        .status-badge { padding: 4px 12px; border-radius: 9999px; font-size: 0.75rem; font-weight: 600; }
        .status-online { background: #dcfce7; color: #166534; }
        .status-offline { background: #fee2e2; color: #991b1b; }
        .progress-bar { transition: width 1s ease-in-out; }
        .signal-bar { transition: all 0.3s ease; }
    </style>
</head>
<body class="bg-slate-50 min-h-screen font-sans">
    <header class="bg-gradient-main text-white shadow-lg">
        <div class="max-w-7xl mx-auto px-4 py-4 flex flex-col md:flex-row justify-between items-center">
            <div class="flex items-center gap-3">
                <div class="text-3xl">🌴</div>
                <div>
                    <h1 class="text-2xl font-bold tracking-wide">Sistem Pemantauan Nira</h1>
                    <p class="text-blue-200 text-sm">Sistem Monitoring Panen Nira Berbasis IoT &amp; ANFIS</p>
                </div>
            </div>
            <div class="flex items-center gap-4 mt-2 md:mt-0">
                <div class="flex items-center gap-2 bg-blue-800/50 px-4 py-2 rounded-full">
                    <span id="headerDot" class="w-2.5 h-2.5 bg-red-400 rounded-full pulse-dot"></span>
                    <span class="text-sm font-medium" id="statusHeader">Menunggu Data</span>
                </div>
                <span class="text-sm text-blue-200" id="lastUpdate">Last update: -</span>
            </div>
        </div>
    </header>

    <main class="max-w-7xl mx-auto px-4 py-6">

        <!-- 3 CARD UTAMA -->
        <div class="grid grid-cols-1 md:grid-cols-3 gap-4 mb-6">

            <!-- Card 1: Volume Nira -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <p class="text-gray-500 text-sm font-medium"><i class="fa-solid fa-flask text-blue-500 mr-1"></i> Volume Nira</p>
                    <span class="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded-full">Real-time</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="volumeDisplay">0.0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">%</span>
                </div>
                <div class="mt-3">
                    <div class="w-full bg-gray-200 rounded-full h-3 overflow-hidden">
                        <div id="volumeBar" class="bg-gradient-to-r from-blue-400 to-blue-600 h-3 rounded-full progress-bar" style="width: 0%;"></div>
                    </div>
                </div>
                <div class="mt-2 flex justify-between text-xs text-gray-400">
                    <span>Kosong</span><span id="volumeText">0.0%</span><span>Penuh</span>
                </div>
            </div>

            <!-- Card 2: Estimasi Waktu Penuh (Hasil ANFIS) -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <p class="text-gray-500 text-sm font-medium"><i class="fa-solid fa-clock text-orange-500 mr-1"></i> Estimasi Waktu Penuh</p>
                    <span class="text-xs bg-orange-100 text-orange-700 px-2 py-1 rounded-full">Hasil ANFIS</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="waktuDisplay">0.0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">menit</span>
                </div>
                <div class="mt-3 text-sm">
                    <span id="waktuStatus" class="text-gray-500">Menunggu data...</span>
                </div>
                <div class="mt-1 text-xs text-gray-400">
                    <i class="fa-solid fa-brain mr-1"></i> Output ANFIS • Perkiraan penuh: <span id="jamPenuhDisplay">-</span>
                </div>
            </div>

            <!-- Card 3: Sinyal RSSI -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <p class="text-gray-500 text-sm font-medium"><i class="fa-solid fa-wifi text-purple-500 mr-1"></i> Kualitas Sinyal</p>
                    <span class="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded-full">LoRa</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="rssiDisplay">0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">dBm</span>
                </div>
                <div class="mt-3 flex items-end gap-1 h-10">
                    <div id="signal-1" class="h-2 w-6 bg-gray-200 rounded-full signal-bar"></div>
                    <div id="signal-2" class="h-4 w-6 bg-gray-200 rounded-full signal-bar"></div>
                    <div id="signal-3" class="h-6 w-6 bg-gray-200 rounded-full signal-bar"></div>
                    <div id="signal-4" class="h-8 w-6 bg-gray-200 rounded-full signal-bar"></div>
                    <div id="signal-5" class="h-10 w-6 bg-gray-200 rounded-full signal-bar"></div>
                </div>
                <div class="mt-1 text-xs text-gray-400"><span id="signalStatus">Tidak ada sinyal</span></div>
            </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
            <div class="lg:col-span-2 bg-white rounded-xl shadow-md p-5 border border-gray-100">
                <div class="flex justify-between items-center mb-4">
                    <h3 class="font-semibold text-gray-700"><i class="fa-solid fa-chart-line text-blue-500 mr-2"></i> Grafik Volume Nira</h3>
                    <span class="text-xs text-gray-400">Data real-time</span>
                </div>
                <div class="h-64"><canvas id="volumeChart"></canvas></div>
            </div>

            <div class="bg-white rounded-xl shadow-md p-5 border border-gray-100">
                <h3 class="font-semibold text-gray-700 mb-4"><i class="fa-solid fa-circle-info text-blue-500 mr-2"></i> Informasi Sistem</h3>
                <div class="space-y-3">
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Status Koneksi</span>
                        <span id="statusBadge" class="status-badge status-offline">Offline</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Status Pengisian</span>
                        <span class="font-medium text-blue-600" id="statusPengisianDisplay">Menunggu...</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Total Data</span>
                        <span class="font-medium text-gray-700" id="totalData">0</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Kecepatan Aliran</span>
                        <span class="font-medium text-gray-700" id="kecepatanDisplay">1.12 %/menit</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Model Prediksi</span>
                        <span class="font-medium text-gray-700">ANFIS Sugeno</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Aturan Fuzzy</span>
                        <span class="font-medium text-gray-700">9 Aturan</span>
                    </div>
                    <div class="flex justify-between items-center">
                        <span class="text-gray-500 text-sm">Fungsi MF</span>
                        <span class="font-medium text-gray-700">Generalized Bell</span>
                    </div>
                </div>
                <div class="mt-4 p-3 bg-blue-50 rounded-lg border border-blue-100">
                    <p class="text-xs text-blue-700"><i class="fa-solid fa-lightbulb mr-1"></i> <span id="tipText">Sistem menunggu data dari sensor...</span></p>
                </div>
            </div>
        </div>

        <div class="mt-6 bg-white rounded-xl shadow-md p-5 border border-gray-100">
            <div class="flex justify-between items-center mb-4">
                <h3 class="font-semibold text-gray-700"><i class="fa-solid fa-list text-blue-500 mr-2"></i> Log Data Terakhir</h3>
            </div>
            <div class="overflow-x-auto">
                <table class="w-full text-sm">
                    <thead>
                        <tr class="bg-gray-50 text-gray-500 text-xs uppercase">
                            <th class="px-4 py-2 text-left">#</th>
                            <th class="px-4 py-2 text-left">Waktu</th>
                            <th class="px-4 py-2 text-left">Volume (%)</th>
                            <th class="px-4 py-2 text-left">Kecepatan Aliran</th>
                            <th class="px-4 py-2 text-left">Estimasi Penuh (ANFIS)</th>
                            <th class="px-4 py-2 text-left">RSSI (dBm)</th>
                            <th class="px-4 py-2 text-left">Status</th>
                        </tr>
                    </thead>
                    <tbody id="logTableBody">
                        <tr><td colspan="7" class="text-center py-4 text-gray-400">Belum ada data</td></tr>
                    </tbody>
                </table>
            </div>
        </div>
    </main>

    <footer class="bg-white border-t border-gray-200 mt-8 py-4 text-center text-sm text-gray-500">
        Sistem Pemantauan Panen Nira v2.0 - IoT &amp; ANFIS
    </footer>

    <script>
        const KECEPATAN_DISPLAY = "1.12 %/menit";

        const ctx = document.getElementById('volumeChart').getContext('2d');
        const volumeChart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [{
                    label: 'Volume Nira (%)',
                    data: [],
                    borderColor: '#2563eb',
                    backgroundColor: 'rgba(37, 99, 235, 0.1)',
                    fill: true,
                    tension: 0.4,
                    pointRadius: 4
                }]
            },
            options: { responsive: true, maintainAspectRatio: false, scales: { y: { min: 0, max: 100 } } }
        });

        function formatDurasiJamMenit(menit) {
            const total = Math.max(0, Number(menit) || 0);
            if (total <= 0) return '0 menit (sudah penuh)';
            const bulat = Math.round(total);
            const jam = Math.floor(bulat / 60);
            const sisa = bulat % 60;
            if (jam === 0) return `${sisa} menit lagi (${total.toFixed(1)} menit)`;
            if (sisa === 0) return `${jam} jam lagi (${total.toFixed(1)} menit)`;
            return `${jam} jam ${sisa} menit lagi (${total.toFixed(1)} menit)`;
        }

        function updateDashboard() {
            fetch('/api/dashboard')
                .then(response => response.json())
                .then(data => {
                    const vol = Number(data.volume || 0);
                    const sisaAnfis = Number(data.sisa_waktu || 0);
                    const rssi = Number(data.rssi || 0);
                    const isOnline = data.status === 'online';

                    document.getElementById('volumeDisplay').textContent = vol.toFixed(1);
                    document.getElementById('volumeBar').style.width = Math.max(0, Math.min(100, vol)) + '%';
                    document.getElementById('volumeText').textContent = vol.toFixed(1) + '%';

                    document.getElementById('waktuDisplay').textContent = sisaAnfis.toFixed(1);
                    document.getElementById('jamPenuhDisplay').textContent = isOnline ? (data.jam_penuh || '-') : '-';

                    const waktuStatusEl = document.getElementById('waktuStatus');
                    if (!isOnline) {
                        waktuStatusEl.textContent = 'Menunggu data...';
                        waktuStatusEl.className = 'text-gray-500';
                    } else if (vol >= 95 || sisaAnfis <= 0) {
                        waktuStatusEl.textContent = 'Wadah sudah penuh / siap panen';
                        waktuStatusEl.className = 'text-red-600 font-semibold';
                    } else {
                        waktuStatusEl.textContent = `Estimasi ANFIS: ${formatDurasiJamMenit(sisaAnfis)}`;
                        waktuStatusEl.className = 'text-orange-600 font-medium';
                    }

                    document.getElementById('rssiDisplay').textContent = rssi;
                    document.getElementById('kecepatanDisplay').textContent = KECEPATAN_DISPLAY;
                    document.getElementById('totalData').textContent = data.total_data || 0;
                    document.getElementById('lastUpdate').textContent = 'Last update: ' + (data.last_update || '-');

                    const badge = document.getElementById('statusBadge');
                    const dot = document.getElementById('headerDot');
                    const statusPengisianText = document.getElementById('statusPengisianDisplay');

                    if (isOnline) {
                        badge.className = 'status-badge status-online';
                        badge.textContent = 'Online';
                        dot.className = 'w-2.5 h-2.5 bg-green-400 rounded-full pulse-dot';
                        document.getElementById('statusHeader').textContent = 'Sistem Aktif';
                    } else {
                        badge.className = 'status-badge status-offline';
                        badge.textContent = 'Offline';
                        dot.className = 'w-2.5 h-2.5 bg-red-400 rounded-full pulse-dot';
                        document.getElementById('statusHeader').textContent = 'Menunggu Data';
                    }

                    statusPengisianText.textContent = data.status_pengisian || 'Menunggu...';
                    if (data.status_pengisian === 'Sedang Mengisi') {
                        statusPengisianText.className = 'font-medium text-green-600';
                    } else if (data.status_pengisian === 'Wadah Penuh (Siap Panen)') {
                        statusPengisianText.className = 'font-medium text-red-600 font-bold';
                    } else if (data.status_pengisian === 'Aliran Terhenti') {
                        statusPengisianText.className = 'font-medium text-orange-500';
                    } else {
                        statusPengisianText.className = 'font-medium text-gray-500';
                    }

                    updateSignalBars(rssi);

                    if (Array.isArray(data.history) && data.history.length > 0) {
                        volumeChart.data.labels = data.history.map(h => h.time);
                        volumeChart.data.datasets[0].data = data.history.map(h => h.volume);
                        volumeChart.update();
                    }

                    if (Array.isArray(data.logs) && data.logs.length > 0) {
                        const tbody = document.getElementById('logTableBody');
                        tbody.innerHTML = '';
                        data.logs.forEach((log, index) => {
                            const logVol = Number(log.volume || 0);
                            const logSisaAnfis = Number(log.sisa_waktu || 0);
                            const statusClass = logVol >= 90 ? 'text-red-600 font-semibold' :
                                               logVol >= 75 ? 'text-orange-500' : 'text-green-500';
                            const statusText = logVol >= 90 ? '⚠️ Siap Panen' :
                                              logVol >= 75 ? '⏳ Hampir Penuh' : '✅ Normal';
                            tbody.innerHTML += `
                                <tr class="border-b border-gray-100 hover:bg-gray-50">
                                    <td class="px-4 py-2 text-gray-500">${data.logs.length - index}</td>
                                    <td class="px-4 py-2 text-gray-700">${log.time}</td>
                                    <td class="px-4 py-2 font-medium">${logVol.toFixed(1)}%</td>
                                    <td class="px-4 py-2">${KECEPATAN_DISPLAY}</td>
                                    <td class="px-4 py-2 font-medium">${formatDurasiJamMenit(logSisaAnfis)}</td>
                                    <td class="px-4 py-2">${log.rssi} dBm</td>
                                    <td class="px-4 py-2 ${statusClass}">${statusText}</td>
                                </tr>
                            `;
                        });
                    }

                    const tip = document.getElementById('tipText');
                    if (!isOnline) {
                        tip.textContent = 'Sistem menunggu data dari sensor...';
                        tip.className = 'text-blue-700';
                    } else if (vol >= 90) {
                        tip.textContent = `⚠️ Volume ${vol.toFixed(1)}% (estimasi ANFIS penuh: ${formatDurasiJamMenit(sisaAnfis)}). Segera lakukan panen.`;
                        tip.className = 'text-red-600 font-medium';
                    } else if (vol >= 75) {
                        tip.textContent = `⏳ Volume ${vol.toFixed(1)}%, estimasi ANFIS penuh ${formatDurasiJamMenit(sisaAnfis)} (kecepatan ${KECEPATAN_DISPLAY}).`;
                        tip.className = 'text-orange-600 font-medium';
                    } else {
                        tip.textContent = `📊 Volume ${vol.toFixed(1)}%, estimasi ANFIS penuh ${formatDurasiJamMenit(sisaAnfis)} (kecepatan ${KECEPATAN_DISPLAY}).`;
                        tip.className = 'text-blue-700';
                    }
                })
                .catch(error => console.error('Error fetching data:', error));
        }

        function updateSignalBars(rssi) {
            const bars = ['signal-1', 'signal-2', 'signal-3', 'signal-4', 'signal-5'];
            const colors = ['bg-red-400', 'bg-orange-400', 'bg-yellow-400', 'bg-green-400', 'bg-green-500'];
            let level = 0;
            if (rssi === 0) level = 0;
            else if (rssi > -60) level = 5;
            else if (rssi > -70) level = 4;
            else if (rssi > -80) level = 3;
            else if (rssi > -90) level = 2;
            else if (rssi > -100) level = 1;

            const status = document.getElementById('signalStatus');
            if (level >= 4) { status.textContent = '📶 Sinyal Kuat'; status.className = 'text-green-500'; }
            else if (level >= 3) { status.textContent = '📶 Sinyal Sedang'; status.className = 'text-yellow-500'; }
            else if (level >= 2) { status.textContent = '📶 Sinyal Lemah'; status.className = 'text-orange-500'; }
            else if (level >= 1) { status.textContent = '📶 Sinyal Sangat Lemah'; status.className = 'text-red-500'; }
            else { status.textContent = '❌ Tidak Ada Sinyal'; status.className = 'text-red-500'; }

            bars.forEach((id, index) => {
                const bar = document.getElementById(id);
                const heightClass = `h-${(index + 1) * 2}`;
                if (index < level) {
                    bar.className = `${heightClass} w-6 ${colors[index]} rounded-full signal-bar`;
                } else {
                    bar.className = `${heightClass} w-6 bg-gray-200 rounded-full signal-bar`;
                }
            });
        }

        setInterval(updateDashboard, 3000);
        setTimeout(updateDashboard, 500);
    </script>
</body>
</html>
"""

# ========================================================
# ROUTING FLASK
# ========================================================

@app.route("/api/nira", methods=["POST"])
def terima_data():
    global data_dashboard, history_data, status_alert_terakhir

    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Tidak ada data JSON"}), 400

        nira = float(data.get("nira_persen", 0))
        rssi = int(data.get("rssi", 0))
        kecepatan = KECEPATAN_ALIRAN_TETAP

        nira = max(0.0, min(100.0, nira))

        if nira >= 95.0:
            status_pengisian = "Wadah Penuh (Siap Panen)"
        elif kecepatan > 0.01:
            status_pengisian = "Sedang Mengisi"
        elif nira <= 5.0:
            status_pengisian = "Wadah Kosong"
        else:
            status_pengisian = "Aliran Terhenti"

        status_panen_notif = ""
        if data_dashboard["nira"] >= 90.0 and nira <= 10.0:
            status_panen_notif = "⚠️ *INFO:* Wadah Baru Saja Dipanen/Dikosongkan! 🧑‍🌾\n\n"
            status_alert_terakhir = 0

        # Estimasi waktu penuh murni dari inferensi model ANFIS
        estimasi_menit = round(hitung_anfis(nira, kecepatan), 1)
        estimasi_detail = format_durasi_jam_menit(estimasi_menit)

        sekarang = sekarang_wib()
        now = sekarang.strftime("%H:%M:%S")
        jam_penuh = hitung_jam_selesai(estimasi_menit, sekarang)

        data_dashboard = {
            "nira": nira,
            "waktu": str(estimasi_menit),
            "estimasi_detail": estimasi_detail,
            "jam_penuh": jam_penuh,
            "rssi": rssi,
            "kecepatan": kecepatan,
            "status": "online",
            "status_pengisian": status_pengisian,
            "last_update": now,
            "total_data": len(history_data.get("volume", [])) + 1,
            "anfis_aktif": True
        }

        history_data["volume"].append(nira)
        history_data["waktu"].append(estimasi_menit)
        history_data["kecepatan"].append(kecepatan)
        history_data["rssi"].append(rssi)
        history_data["timestamp"].append(now)

        if len(history_data["volume"]) > MAX_HISTORY:
            history_data["volume"] = history_data["volume"][-MAX_HISTORY:]
            history_data["waktu"] = history_data["waktu"][-MAX_HISTORY:]
            history_data["kecepatan"] = history_data["kecepatan"][-MAX_HISTORY:]
            history_data["rssi"] = history_data["rssi"][-MAX_HISTORY:]
            history_data["timestamp"] = history_data["timestamp"][-MAX_HISTORY:]

        update_blynk("V1", nira)
        update_blynk("V2", status_pengisian)
        update_blynk("V3", estimasi_menit)

        if nira < 10.0 and status_alert_terakhir > 0:
            status_alert_terakhir = 0

        pesan_estimasi = f"\n⏳ *Estimasi penuh (ANFIS):* {estimasi_detail} (pukul ±{jam_penuh})"
        pesan_kecepatan = f"\n📊 *Kecepatan aliran:* {kecepatan:.2f} %/menit"
        pesan_status = f"\n📌 *Status:* {status_pengisian}"

        if nira >= 95.0 and status_alert_terakhir < 95:
            kirim_telegram(
                status_panen_notif +
                f"🚨 *NIRA SIAP PANEN!*\n\n"
                f"📊 Volume: {nira:.1f}%\n"
                f"{pesan_status}{pesan_kecepatan}{pesan_estimasi}\n\n"
                f"Silakan segera lakukan proses pemanenan! 🌴"
            )
            status_alert_terakhir = 95
        elif nira >= 75.0 and status_alert_terakhir < 75:
            kirim_telegram(
                status_panen_notif +
                f"⚠️ *Notifikasi Pengisian:*\n\n"
                f"📊 Volume: {nira:.1f}%\n"
                f"{pesan_status}{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 75
        elif nira >= 50.0 and status_alert_terakhir < 50:
            kirim_telegram(
                status_panen_notif +
                f"ℹ️ *Notifikasi Pengisian:*\n\n"
                f"📊 Volume: {nira:.1f}%\n"
                f"{pesan_status}{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 50
        elif nira >= 25.0 and status_alert_terakhir < 25:
            kirim_telegram(
                status_panen_notif +
                f"ℹ️ *Notifikasi Pengisian:*\n\n"
                f"📊 Volume: {nira:.1f}%\n"
                f"{pesan_status}{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 25
        elif status_panen_notif != "":
            kirim_telegram(status_panen_notif)

        return jsonify({
            "status": "success",
            "estimasi": estimasi_menit,
            "estimasi_detail": estimasi_detail,
            "jam_penuh": jam_penuh,
            "volume": nira,
            "kecepatan": kecepatan,
            "status_pengisian": status_pengisian,
            "sumber_prediksi": "ANFIS_Murni"
        })

    except Exception as e:
        return jsonify({"error": str(e), "model_loaded": model is not None}), 500


@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    global data_dashboard, history_data

    chart_data = []
    logs = []

    if len(history_data["timestamp"]) > 0:
        start = max(0, len(history_data["timestamp"]) - 50)
        for i in range(start, len(history_data["timestamp"])):
            chart_data.append({
                "time": history_data["timestamp"][i],
                "volume": history_data["volume"][i]
            })

        start_log = max(0, len(history_data["timestamp"]) - 10)
        for i in range(start_log, len(history_data["timestamp"])):
            logs.append({
                "time": history_data["timestamp"][i],
                "volume": history_data["volume"][i],
                "kecepatan": KECEPATAN_ALIRAN_TETAP,
                "sisa_waktu": history_data["waktu"][i],
                "rssi": history_data["rssi"][i]
            })
        logs.reverse()

    return jsonify({
        "volume": data_dashboard.get("nira", 0.0),
        "sisa_waktu": float(data_dashboard.get("waktu", 0.0)),
        "estimasi_detail": data_dashboard.get("estimasi_detail", "Menunggu data..."),
        "jam_penuh": data_dashboard.get("jam_penuh", "-"),
        "rssi": data_dashboard.get("rssi", 0),
        "kecepatan": KECEPATAN_ALIRAN_TETAP,
        "status": data_dashboard.get("status", "offline"),
        "status_pengisian": data_dashboard.get("status_pengisian", "Menunggu..."),
        "last_update": data_dashboard.get("last_update", "-"),
        "total_data": data_dashboard.get("total_data", 0),
        "anfis_aktif": model is not None,
        "history": chart_data,
        "logs": logs
    })


@app.route("/api/test", methods=["GET"])
def test_api():
    return jsonify({
        "status": "ok",
        "message": "API pemantauan nira berjalan!",
        "model_loaded": model is not None,
        "scaler_loaded": scaler_X is not None and scaler_Y is not None,
        "model_error": model_error_msg,
        "waktu_wib": sekarang_wib().strftime("%Y-%m-%d %H:%M:%S WIB")
    })


@app.route("/", methods=["GET"])
def home():
    return render_template_string(HTML_TEMPLATE)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)