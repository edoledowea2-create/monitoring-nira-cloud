# -*- coding: utf-8 -*-
"""Smart Bumbung - Monitoring Nira Berbasis IoT & ANFIS
Sistem monitoring volume nira dengan prediksi ANFIS, dashboard real-time,
notifikasi Telegram, dan integrasi Blynk.
"""

import os
import joblib
import requests
import numpy as np
import pandas as pd
from flask import Flask, request, jsonify, render_template_string
from datetime import datetime
import json

app = Flask(__name__)

# ========================================================
# KONFIGURASI
# ========================================================
BLYNK_AUTH_TOKEN = "iQzz4E6ABVj5obYjRrIwz4wlWkmHGjfd"
TELEGRAM_BOT_TOKEN = "8767838621:AAHWZbaae8bgf3MOS5hZauYDCz84DnxxFw4"
TELEGRAM_CHAT_ID = "8178380257"

# ========================================================
# DUMMY CLASS UNTUK LOAD MODEL
# ========================================================
class ANFIS_Smart_Bumbung:
    def __init__(self):
        self.premis_input1 = None
        self.premis_input2 = None
        self.konsekuen = None

import __main__
__main__.ANFIS_Smart_Bumbung = ANFIS_Smart_Bumbung

# ========================================================
# LOAD MODEL ANFIS
# ========================================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
model_path = os.path.join(BASE_DIR, 'model_anfis_murni.pkl')
scaler_x_path = os.path.join(BASE_DIR, 'scaler_X.pkl')
scaler_y_path = os.path.join(BASE_DIR, 'scaler_Y.pkl')

# Load model jika ada
model = None
scaler_X = None
scaler_Y = None

try:
    model = joblib.load(model_path)
    print("✅ Model ANFIS berhasil di-load!")
except Exception as e:
    print(f"⚠️ Model ANFIS tidak ditemukan: {e}")
    model = None

try:
    scaler_X = joblib.load(scaler_x_path)
    scaler_Y = joblib.load(scaler_y_path)
    print("✅ Scaler berhasil di-load!")
except Exception as e:
    print(f"⚠️ Scaler tidak ditemukan: {e}")
    scaler_X = None
    scaler_Y = None

# ========================================================
# GLOBAL STATE
# ========================================================
data_dashboard = {
    "nira": 0.0,
    "waktu": "0.0",
    "baterai": 100.0,
    "rssi": 0,
    "kecepatan": 0.0,
    "status": "Menunggu Data",
    "last_update": "-",
    "total_data": 0
}

history_data = {
    "volume": [],
    "waktu": [],
    "timestamp": []
}

status_alert_terakhir = 0
MAX_HISTORY = 100

# ========================================================
# FUNGSI INFERENSI ANFIS
# ========================================================
def hitung_anfis(volume, kecepatan):
    """
    Menghitung prediksi sisa waktu menggunakan model ANFIS
    
    Parameters:
    volume: float - Volume nira saat ini (%)
    kecepatan: float - Kecepatan aliran (%/menit)
    
    Returns:
    float - Sisa waktu (menit)
    """
    # Jika kecepatan <= 0, gunakan default
    if kecepatan <= 0:
        kecepatan = 0.5
    
    # Jika model ANFIS tersedia
    if model is not None:
        try:
            # Jika ada scaler, normalisasi input
            if scaler_X is not None and scaler_Y is not None:
                X_input = np.array([[volume, kecepatan]])
                X_scaled = scaler_X.transform(X_input)
                pred_scaled = model.predict(X_scaled)
                pred_actual = scaler_Y.inverse_transform(pred_scaled.reshape(-1, 1)).flatten()[0]
                return max(0, pred_actual)
            else:
                # Tanpa scaler, gunakan direct predict
                result = model.predict([[volume, kecepatan]])
                return float(result[0])
        except Exception as e:
            print(f"Error ANFIS: {e}")
            # Fallback ke rumus sederhana
            return (100 - volume) / kecepatan if kecepatan > 0 else 999
    
    # Fallback: rumus sederhana
    if kecepatan <= 0:
        return 999.0
    return (100 - volume) / kecepatan

# ========================================================
# FUNGSI BLYNK
# ========================================================
def update_blynk(pin, value):
    """Kirim data ke Blynk Cloud"""
    if not BLYNK_AUTH_TOKEN:
        return
    url = f"https://sgp1.blynk.cloud/external/api/update?token={BLYNK_AUTH_TOKEN}&{pin.upper()}={value}"
    try:
        requests.get(url, timeout=5)
    except:
        pass

# ========================================================
# FUNGSI TELEGRAM
# ========================================================
def kirim_telegram(pesan):
    """Kirim notifikasi ke Telegram"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={
            "chat_id": TELEGRAM_CHAT_ID,
            "text": pesan,
            "parse_mode": "Markdown"
        }, timeout=5)
    except:
        pass

# ========================================================
# DASHBOARD HTML (LENGKAP)
# ========================================================
HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="id">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🌴 Smart Bumbung - Monitoring Nira</title>
    <script src="https://cdn.tailwindcss.com"></script>
    <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css" rel="stylesheet">
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        @keyframes pulse {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.5; }
        }
        .pulse-dot {
            animation: pulse 1.5s ease-in-out infinite;
        }
        .card-hover:hover {
            transform: translateY(-4px);
            box-shadow: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04);
        }
        .transition-card {
            transition: all 0.3s ease;
        }
        .bg-gradient-main {
            background: linear-gradient(135deg, #1e3a5f 0%, #2d6a9f 100%);
        }
        .bg-gradient-card {
            background: linear-gradient(135deg, #ffffff 0%, #f8fafc 100%);
        }
        .status-badge {
            padding: 4px 12px;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
        }
        .status-online { background: #dcfce7; color: #166534; }
        .status-offline { background: #fee2e2; color: #991b1b; }
        .status-warning { background: #fef3c7; color: #92400e; }
        .progress-bar {
            transition: width 1s ease-in-out;
        }
        .signal-bar {
            transition: all 0.3s ease;
        }
    </style>
</head>
<body class="bg-slate-50 min-h-screen font-sans">

    <!-- ===== HEADER ===== -->
    <header class="bg-gradient-main text-white shadow-lg">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
            <div class="flex flex-col md:flex-row justify-between items-center">
                <div class="flex items-center gap-3">
                    <div class="text-3xl">🌴</div>
                    <div>
                        <h1 class="text-2xl font-bold tracking-wide">Smart Bumbung</h1>
                        <p class="text-blue-200 text-sm">Sistem Monitoring Panen Nira Berbasis IoT &amp; ANFIS</p>
                    </div>
                </div>
                <div class="flex items-center gap-4 mt-2 md:mt-0">
                    <div class="flex items-center gap-2 bg-blue-800/50 px-4 py-2 rounded-full">
                        <span class="w-2.5 h-2.5 bg-green-400 rounded-full pulse-dot"></span>
                        <span class="text-sm font-medium" id="statusHeader">Sistem Aktif</span>
                    </div>
                    <span class="text-sm text-blue-200" id="lastUpdate">Last update: -</span>
                </div>
            </div>
        </div>
    </header>

    <!-- ===== MAIN CONTENT ===== -->
    <main class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6">
        
        <!-- ===== 4 CARD UTAMA ===== -->
        <div class="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-6">
            
            <!-- Card 1: Volume Nira -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <div>
                        <p class="text-gray-500 text-sm font-medium">
                            <i class="fa-solid fa-flask text-blue-500 mr-1"></i> Volume Nira
                        </p>
                    </div>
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
                    <span>Kosong</span>
                    <span id="volumeText">0.0%</span>
                    <span>Penuh</span>
                </div>
            </div>

            <!-- Card 2: Sisa Waktu (Hasil ANFIS) -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <div>
                        <p class="text-gray-500 text-sm font-medium">
                            <i class="fa-solid fa-clock text-orange-500 mr-1"></i> Sisa Waktu
                        </p>
                    </div>
                    <span class="text-xs bg-orange-100 text-orange-700 px-2 py-1 rounded-full">Prediksi ANFIS</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="waktuDisplay">0.0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">menit</span>
                </div>
                <div class="mt-3 text-sm">
                    <span id="waktuStatus" class="text-gray-500">Menunggu data...</span>
                </div>
                <div class="mt-1 text-xs text-gray-400">
                    <i class="fa-solid fa-brain mr-1"></i> Berdasarkan model ANFIS
                </div>
            </div>

            <!-- Card 3: Baterai -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <div>
                        <p class="text-gray-500 text-sm font-medium">
                            <i class="fa-solid fa-battery-three-quarters text-green-500 mr-1"></i> Baterai
                        </p>
                    </div>
                    <span class="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded-full">IoT Device</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="bateraiDisplay">100.0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">%</span>
                </div>
                <div class="mt-3">
                    <div class="w-full bg-gray-200 rounded-full h-3 overflow-hidden">
                        <div id="bateraiBar" class="bg-gradient-to-r from-green-400 to-green-600 h-3 rounded-full progress-bar" style="width: 100%;"></div>
                    </div>
                </div>
                <div class="mt-1 text-xs text-gray-400">
                    <i class="fa-regular fa-solar-panel mr-1"></i> Solar Powerbank
                </div>
            </div>

            <!-- Card 4: Sinyal RSSI -->
            <div class="bg-gradient-card rounded-xl shadow-md p-5 border border-gray-100 card-hover transition-card">
                <div class="flex justify-between items-start mb-2">
                    <div>
                        <p class="text-gray-500 text-sm font-medium">
                            <i class="fa-solid fa-wifi text-purple-500 mr-1"></i> Kualitas Sinyal
                        </p>
                    </div>
                    <span class="text-xs text-gray-400 bg-gray-100 px-2 py-1 rounded-full">LoRa</span>
                </div>
                <div class="flex items-end gap-2">
                    <span class="text-4xl font-bold text-gray-800" id="rssiDisplay">0</span>
                    <span class="text-lg text-gray-500 font-medium mb-1">dBm</span>
                </div>
                <div class="mt-3">
                    <div class="flex gap-1">
                        <div id="signal-1" class="h-2 w-6 bg-gray-300 rounded-full signal-bar"></div>
                        <div id="signal-2" class="h-4 w-6 bg-gray-300 rounded-full signal-bar"></div>
                        <div id="signal-3" class="h-6 w-6 bg-gray-300 rounded-full signal-bar"></div>
                        <div id="signal-4" class="h-8 w-6 bg-gray-300 rounded-full signal-bar"></div>
                        <div id="signal-5" class="h-10 w-6 bg-gray-300 rounded-full signal-bar"></div>
                    </div>
                </div>
                <div class="mt-1 text-xs text-gray-400">
                    <span id="signalStatus">Tidak ada sinyal</span>
                </div>
            </div>
        </div>

        <!-- ===== ROW KEDUA: Grafik + Info Tambahan ===== -->
        <div class="grid grid-cols-1 lg:grid-cols-3 gap-6">
            
            <!-- Grafik Volume vs Waktu (2 kolom) -->
            <div class="lg:col-span-2 bg-white rounded-xl shadow-md p-5 border border-gray-100">
                <div class="flex justify-between items-center mb-4">
                    <h3 class="font-semibold text-gray-700">
                        <i class="fa-solid fa-chart-line text-blue-500 mr-2"></i> Grafik Volume Nira
                    </h3>
                    <span class="text-xs text-gray-400">Data real-time</span>
                </div>
                <div class="h-64">
                    <canvas id="volumeChart"></canvas>
                </div>
            </div>

            <!-- Info Tambahan (1 kolom) -->
            <div class="bg-white rounded-xl shadow-md p-5 border border-gray-100">
                <h3 class="font-semibold text-gray-700 mb-4">
                    <i class="fa-solid fa-circle-info text-blue-500 mr-2"></i> Informasi Sistem
                </h3>
                
                <div class="space-y-3">
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Status</span>
                        <span id="statusBadge" class="status-badge status-online">Online</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Total Data</span>
                        <span class="font-medium text-gray-700" id="totalData">0</span>
                    </div>
                    <div class="flex justify-between items-center border-b border-gray-100 pb-2">
                        <span class="text-gray-500 text-sm">Kecepatan Aliran</span>
                        <span class="font-medium text-gray-700" id="kecepatanDisplay">0.00 %/menit</span>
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
                    <p class="text-xs text-blue-700">
                        <i class="fa-solid fa-lightbulb mr-1"></i> 
                        <span id="tipText">Sistem menunggu data dari sensor...</span>
                    </p>
                </div>
            </div>
        </div>

        <!-- ===== ROW KETIGA: Log Data ===== -->
        <div class="mt-6 bg-white rounded-xl shadow-md p-5 border border-gray-100">
            <div class="flex justify-between items-center mb-4">
                <h3 class="font-semibold text-gray-700">
                    <i class="fa-solid fa-list text-blue-500 mr-2"></i> Log Data Terakhir
                </h3>
                <span class="text-xs text-gray-400">10 data terakhir</span>
            </div>
            <div class="overflow-x-auto">
                <table class="w-full text-sm">
                    <thead>
                        <tr class="bg-gray-50 text-gray-500 text-xs uppercase">
                            <th class="px-4 py-2 text-left">#</th>
                            <th class="px-4 py-2 text-left">Waktu</th>
                            <th class="px-4 py-2 text-left">Volume (%)</th>
                            <th class="px-4 py-2 text-left">Kecepatan (%/menit)</th>
                            <th class="px-4 py-2 text-left">Sisa Waktu (menit)</th>
                            <th class="px-4 py-2 text-left">RSSI (dBm)</th>
                            <th class="px-4 py-2 text-left">Status</th>
                        </tr>
                    </thead>
                    <tbody id="logTableBody">
                        <tr>
                            <td colspan="7" class="text-center py-4 text-gray-400">Belum ada data</td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </div>

    </main>

    <!-- ===== FOOTER ===== -->
    <footer class="bg-white border-t border-gray-200 mt-8">
        <div class="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
            <div class="flex flex-col md:flex-row justify-between items-center text-sm text-gray-500">
                <span>🌴 Smart Bumbung v2.0 - Sistem Monitoring Panen Nira</span>
                <span>Dibangun dengan Flask + ANFIS + <i class="fa-solid fa-heart text-red-400"></i></span>
            </div>
        </div>
    </footer>

    <!-- ===== SCRIPT ===== -->
    <script>
        // ==========================================
        // CHART JS - GRAFIK VOLUME
        // ==========================================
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
                    pointRadius: 4,
                    pointBackgroundColor: '#2563eb'
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: true,
                        position: 'top'
                    }
                },
                scales: {
                    y: {
                        min: 0,
                        max: 100,
                        ticks: {
                            callback: function(value) { return value + '%'; }
                        }
                    },
                    x: {
                        ticks: {
                            maxTicksLimit: 10,
                            font: { size: 9 }
                        }
                    }
                }
            }
        });

        // ==========================================
        // UPDATE DASHBOARD
        // ==========================================
        function updateDashboard() {
            fetch('/api/dashboard')
                .then(response => response.json())
                .then(data => {
                    // Update cards
                    document.getElementById('volumeDisplay').textContent = data.volume.toFixed(1);
                    document.getElementById('volumeBar').style.width = data.volume + '%';
                    document.getElementById('volumeText').textContent = data.volume.toFixed(1) + '%';
                    
                    document.getElementById('waktuDisplay').textContent = data.sisa_waktu.toFixed(1);
                    
                    document.getElementById('bateraiDisplay').textContent = data.baterai.toFixed(0);
                    document.getElementById('bateraiBar').style.width = data.baterai + '%';
                    
                    document.getElementById('rssiDisplay').textContent = data.rssi;
                    document.getElementById('kecepatanDisplay').textContent = data.kecepatan.toFixed(2) + ' %/menit';
                    document.getElementById('totalData').textContent = data.total_data;
                    document.getElementById('lastUpdate').textContent = 'Last update: ' + data.last_update;
                    
                    // Update status badge
                    const badge = document.getElementById('statusBadge');
                    if (data.status === 'online') {
                        badge.className = 'status-badge status-online';
                        badge.textContent = 'Online';
                        document.getElementById('statusHeader').textContent = 'Sistem Aktif';
                    } else {
                        badge.className = 'status-badge status-offline';
                        badge.textContent = 'Offline';
                        document.getElementById('statusHeader').textContent = 'Menunggu Data';
                    }
                    
                    // Update sinyal
                    updateSignalBars(data.rssi);
                    
                    // Update grafik
                    if (data.history && data.history.length > 0) {
                        const history = data.history;
                        const labels = history.map(h => h.time);
                        const volumes = history.map(h => h.volume);
                        
                        volumeChart.data.labels = labels;
                        volumeChart.data.datasets[0].data = volumes;
                        volumeChart.update();
                    }
                    
                    // Update log table
                    if (data.logs && data.logs.length > 0) {
                        const tbody = document.getElementById('logTableBody');
                        tbody.innerHTML = '';
                        data.logs.forEach((log, index) => {
                            const statusClass = log.volume >= 90 ? 'text-red-600 font-semibold' : 
                                               log.volume >= 75 ? 'text-orange-500' : 'text-green-500';
                            const statusText = log.volume >= 90 ? '⚠️ Siap Panen' :
                                              log.volume >= 75 ? '⏳ Hampir Penuh' : '✅ Normal';
                            tbody.innerHTML += `
                                <tr class="border-b border-gray-100 hover:bg-gray-50">
                                    <td class="px-4 py-2 text-gray-500">${data.logs.length - index}</td>
                                    <td class="px-4 py-2 text-gray-700">${log.time}</td>
                                    <td class="px-4 py-2 font-medium">${log.volume.toFixed(1)}%</td>
                                    <td class="px-4 py-2">${log.kecepatan.toFixed(2)}</td>
                                    <td class="px-4 py-2 font-medium">${log.sisa_waktu.toFixed(1)}</td>
                                    <td class="px-4 py-2">${log.rssi} dBm</td>
                                    <td class="px-4 py-2 ${statusClass}">${statusText}</td>
                                </tr>
                            `;
                        });
                    }
                    
                    // Update tip
                    const tip = document.getElementById('tipText');
                    if (data.volume >= 90) {
                        tip.textContent = '⚠️ Volume sudah mencapai ' + data.volume.toFixed(1) + '%! Segera lakukan panen.';
                        tip.className = 'text-red-600 font-medium';
                    } else if (data.volume >= 75) {
                        tip.textContent = '⏳ Volume ' + data.volume.toFixed(1) + '%, estimasi sisa ' + data.sisa_waktu.toFixed(1) + ' menit lagi.';
                        tip.className = 'text-orange-600 font-medium';
                    } else if (data.volume > 0) {
                        tip.textContent = '📊 Volume ' + data.volume.toFixed(1) + '%, sedang mengisi dengan kecepatan ' + data.kecepatan.toFixed(2) + '%/menit.';
                        tip.className = 'text-blue-700';
                    } else {
                        tip.textContent = 'Sistem menunggu data dari sensor...';
                        tip.className = 'text-blue-700';
                    }
                })
                .catch(error => {
                    console.error('Error fetching data:', error);
                });
        }

        // ==========================================
        // UPDATE SIGNAL BARS
        // ==========================================
        function updateSignalBars(rssi) {
            const bars = ['signal-1', 'signal-2', 'signal-3', 'signal-4', 'signal-5'];
            const colors = ['bg-red-400', 'bg-orange-400', 'bg-yellow-400', 'bg-green-400', 'bg-green-500'];
            
            // Hitung level sinyal (5 level)
            let level = 0;
            if (rssi > -60) level = 5;
            else if (rssi > -70) level = 4;
            else if (rssi > -80) level = 3;
            else if (rssi > -90) level = 2;
            else if (rssi > -100) level = 1;
            
            const status = document.getElementById('signalStatus');
            if (level >= 4) {
                status.textContent = '📶 Sinyal Kuat';
                status.className = 'text-green-500';
            } else if (level >= 3) {
                status.textContent = '📶 Sinyal Sedang';
                status.className = 'text-yellow-500';
            } else if (level >= 2) {
                status.textContent = '📶 Sinyal Lemah';
                status.className = 'text-orange-500';
            } else if (level >= 1) {
                status.textContent = '📶 Sinyal Sangat Lemah';
                status.className = 'text-red-500';
            } else {
                status.textContent = '❌ Tidak Ada Sinyal';
                status.className = 'text-red-500';
            }
            
            // Update bars
            bars.forEach((id, index) => {
                const bar = document.getElementById(id);
                if (index < level) {
                    bar.className = `h-${(index + 1) * 2 + 2} w-6 ${colors[index]} rounded-full signal-bar`;
                } else {
                    bar.className = `h-${(index + 1) * 2 + 2} w-6 bg-gray-200 rounded-full signal-bar`;
                }
            });
        }

        // ==========================================
        // AUTO REFRESH
        // ==========================================
        // Update setiap 3 detik
        setInterval(updateDashboard, 3000);
        
        // Initial load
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
    """Endpoint untuk menerima data dari ESP32/Node Transmitter"""
    global data_dashboard, history_data, status_alert_terakhir
    
    try:
        data = request.json
        if not data:
            return jsonify({"error": "Tidak ada data JSON"}), 400

        # Ambil data dari request
        nira = float(data.get("nira_persen", 0))
        rssi = int(data.get("rssi", 0))
        kecepatan = float(data.get("kecepatan", 0.5))
        
        # Validasi
        nira = max(0, min(100, nira))
        kecepatan = max(0.1, kecepatan)
        
        # Deteksi status panen (volume drop drastis)
        status_panen_notif = ""
        if data_dashboard["nira"] >= 90.0 and nira <= 10.0:
            status_panen_notif = "⚠️ *INFO:* Wadah Baru Saja Dipanen/Dikosongkan! 🧑‍🌾\n\n"
            status_alert_terakhir = 0

        # 1. ANFIS INFERENCE
        estimasi_menit = round(hitung_anfis(nira, kecepatan), 1)
        
        # 2. Update Global Data
        now = datetime.now().strftime("%H:%M:%S")
        data_dashboard = {
            "nira": nira,
            "waktu": str(estimasi_menit),
            "baterai": 100.0,
            "rssi": rssi,
            "kecepatan": kecepatan,
            "status": "online",
            "last_update": now,
            "total_data": len(history_data.get("volume", [])) + 1
        }
        
        # 3. Simpan history
        history_data["volume"].append(nira)
        history_data["waktu"].append(estimasi_menit)
        history_data["timestamp"].append(now)
        
        # Batasi history
        if len(history_data["volume"]) > MAX_HISTORY:
            history_data["volume"] = history_data["volume"][-MAX_HISTORY:]
            history_data["waktu"] = history_data["waktu"][-MAX_HISTORY:]
            history_data["timestamp"] = history_data["timestamp"][-MAX_HISTORY:]
        
        # 4. Kirim ke Blynk
        update_blynk("V1", nira)
        update_blynk("V2", "Running")
        update_blynk("V3", estimasi_menit)
        update_blynk("V4", 100.0)
        
        # 5. LOGIKA TELEGRAM ALERT
        if nira < 10.0 and status_alert_terakhir > 0:
            status_alert_terakhir = 0
            
        pesan_estimasi = f"\n⏳ *Estimasi sisa waktu:* {estimasi_menit} menit lagi sebelum penuh."
        pesan_kecepatan = f"\n📊 *Kecepatan aliran:* {kecepatan:.2f}%/menit"

        if nira >= 95.0 and status_alert_terakhir < 95:
            kirim_telegram(
                status_panen_notif + 
                f"🚨 *NIRA SIAP PANEN!* \n"
                f"📊 Volume: {nira:.1f}%\n"
                f"📊 Kecepatan: {kecepatan:.2f}%/menit\n"
                f"⏳ Estimasi: {estimasi_menit} menit\n\n"
                f"Silakan segera lakukan proses pemanenan! 🌴"
            )
            status_alert_terakhir = 95
        elif nira >= 75.0 and status_alert_terakhir < 75:
            kirim_telegram(
                status_panen_notif + 
                f"⚠️ *Notifikasi Pengisian:* \n"
                f"📊 Volume: {nira:.1f}%{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 75
        elif nira >= 50.0 and status_alert_terakhir < 50:
            kirim_telegram(
                status_panen_notif + 
                f"ℹ️ *Notifikasi Pengisian:* \n"
                f"📊 Volume: {nira:.1f}%{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 50
        elif nira >= 25.0 and status_alert_terakhir < 25:
            kirim_telegram(
                status_panen_notif + 
                f"ℹ️ *Notifikasi Pengisian:* \n"
                f"📊 Volume: {nira:.1f}%{pesan_kecepatan}{pesan_estimasi}"
            )
            status_alert_terakhir = 25
        elif status_panen_notif != "":
            kirim_telegram(status_panen_notif)
        
        return jsonify({
            "status": "success",
            "estimasi": estimasi_menit,
            "volume": nira,
            "kecepatan": kecepatan
        })
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/dashboard", methods=["GET"])
def get_dashboard():
    """Endpoint untuk dashboard (data terbaru + history)"""
    global data_dashboard, history_data
    
    # Siapkan data untuk chart
    chart_data = []
    logs = []
    
    if len(history_data["timestamp"]) > 0:
        # Ambil 50 data terakhir untuk chart
        start = max(0, len(history_data["timestamp"]) - 50)
        for i in range(start, len(history_data["timestamp"])):
            chart_data.append({
                "time": history_data["timestamp"][i],
                "volume": history_data["volume"][i]
            })
        
        # Ambil 10 data terakhir untuk log
        start_log = max(0, len(history_data["timestamp"]) - 10)
        for i in range(start_log, len(history_data["timestamp"])):
            logs.append({
                "time": history_data["timestamp"][i],
                "volume": history_data["volume"][i],
                "kecepatan": data_dashboard.get("kecepatan", 0),
                "sisa_waktu": history_data["waktu"][i],
                "rssi": data_dashboard.get("rssi", 0)
            })
        # Balik urutan agar yang terbaru di atas
        logs.reverse()
    
    return jsonify({
        "volume": data_dashboard.get("nira", 0),
        "sisa_waktu": float(data_dashboard.get("waktu", 0)),
        "baterai": data_dashboard.get("baterai", 0),
        "rssi": data_dashboard.get("rssi", 0),
        "kecepatan": data_dashboard.get("kecepatan", 0),
        "status": data_dashboard.get("status", "offline"),
        "last_update": data_dashboard.get("last_update", "-"),
        "total_data": data_dashboard.get("total_data", 0),
        "history": chart_data,
        "logs": logs
    })


@app.route("/api/test", methods=["GET"])
def test_api():
    """Endpoint untuk testing (kirim data dummy)"""
    return jsonify({
        "status": "ok",
        "message": "API Smart Bumbung berjalan!",
        "model_loaded": model is not None,
        "scaler_loaded": scaler_X is not None and scaler_Y is not None
    })


@app.route("/api/model/info", methods=["GET"])
def model_info():
    """Informasi tentang model ANFIS yang digunakan"""
    info = {
        "model_loaded": model is not None,
        "type": str(type(model)) if model else None,
        "n_inputs": getattr(model, "n_inputs", None),
        "n_mf": getattr(model, "n_mf", None),
        "n_rules": getattr(model, "n_rules", None),
        "epochs": getattr(model, "epochs", None)
    }
    return jsonify(info)


@app.route("/", methods=["GET"])
def home():
    """Halaman utama dashboard"""
    return render_template_string(HTML_TEMPLATE)


# ========================================================
# MAIN
# ========================================================
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)