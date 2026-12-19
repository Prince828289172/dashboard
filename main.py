# ============================================================
# STUNER SERVER DASHBOARD — READY TO RUN
# ============================================================
import os
import re
import json
import uuid
import time
import secrets
import hashlib
import threading
from functools import wraps

import requests
from flask import (
    Flask, request, redirect, url_for, render_template_string,
    make_response, session, Response
)

app = Flask(__name__)

# ================= CONFIG =================

_secret = os.environ.get("SECRET_KEY")
if not _secret:
    _secret = "dev-" + uuid.uuid4().hex
    print("⚠️  SECRET_KEY env not set — using random (sessions reset on restart)")
app.secret_key = _secret

ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "STUN3R_X_FAIZU")
DATA_FILE = "approved_data.json"

# Asli backend URLs (browser ko kabhi nahi dikhenge)
SERVER_BACKENDS = {
    "cookie":   "http://prem-eu3.bot-hosting.net:20946",
    "endtoend": "https://stunere2e.streamlit.app",
    "whatsapp": "http://prem-eu1.bot-hosting.net:20488",
}

cleanup_lock = threading.RLock()

# ================= DATA MANAGEMENT =================

def load_data():
    try:
        if os.path.exists(DATA_FILE):
            with open(DATA_FILE, "r") as f:
                data = json.load(f)
            # Old format → list format
            if isinstance(data.get("approved"), dict):
                data["approved"] = list(data["approved"].keys())
            for k in ("approved", "pending", "rejected"):
                data.setdefault(k, [])
            return data
    except Exception as e:
        print(f"Data load error: {e}")
    return {"approved": [], "pending": [], "rejected": []}


def save_data():
    with cleanup_lock:
        tmp = DATA_FILE + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(approved_data, f, indent=4)
            os.replace(tmp, DATA_FILE)
        except Exception as e:
            print(f"Error saving data: {e}")


approved_data = load_data()

# ================= HELPERS =================

def is_device_approved():
    did = request.cookies.get("device_id")
    return bool(did) and did in approved_data["approved"]


def admin_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("is_admin"):
            return redirect(url_for("admin_panel"))
        return f(*a, **k)
    return w


def csrf_protect(f):
    @wraps(f)
    def w(*a, **k):
        if request.method == "POST":
            if request.form.get("csrf") != session.get("csrf"):
                return Response("CSRF token invalid", 403)
        return f(*a, **k)
    return w


@app.context_processor
def inject_csrf():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"csrf_token": session["csrf"]}

# ================= TEMPLATES =================

APPROVAL_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Secure Access</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
    background:linear-gradient(135deg,#0a2f1d,#064e3b);color:#f0fdf4;min-height:100vh;
    display:flex;align-items:center;justify-content:center;padding:15px}
.auth-card{background:rgba(30,58,45,.95);backdrop-filter:blur(10px);border-radius:16px;
    padding:20px;width:100%;max-width:380px;border:1px solid rgba(13,148,136,.3);
    box-shadow:0 12px 30px rgba(0,0,0,.25)}
.header-image{width:100%;height:140px;object-fit:cover;border-radius:12px;margin-bottom:15px;
    border:2px solid rgba(20,83,45,.5)}
.logo{text-align:center;margin-bottom:15px}
.logo h1{font-size:20px;font-weight:600;margin-bottom:4px}
.logo p{color:#86efac;font-size:12px}
.device-id-container{background:rgba(13,148,136,.1);border:1px solid rgba(13,148,136,.2);
    border-radius:10px;padding:15px;margin:15px 0}
.device-id-label{display:block;font-size:12px;color:#0d9488;margin-bottom:6px;font-weight:500}
.device-id{font-family:monospace;font-size:13px;font-weight:500;color:#bbf7d0;
    word-break:break-all;padding:8px 10px;background:rgba(0,0,0,.15);border-radius:6px;
    border-left:3px solid #10b981;cursor:pointer}
.status-container{margin:15px 0;padding:12px;border-radius:10px;background:rgba(255,255,255,.03);
    text-align:center}
.status-icon{font-size:24px;margin-bottom:8px}
.status-title{font-size:16px;font-weight:600;margin-bottom:6px}
.status-pending{color:#f59e0b}
.status-approved{color:#10b981}
.status-rejected{color:#f43f5e}
.status-message{color:#bbf7d0;line-height:1.4;font-size:13px;opacity:.9}
.btn{display:flex;align-items:center;justify-content:center;gap:8px;padding:12px 18px;
    border-radius:8px;font-size:14px;font-weight:500;cursor:pointer;transition:all .2s;
    width:100%;border:none;margin:6px 0;text-decoration:none}
.btn-primary{background:linear-gradient(135deg,#10b981,#0d9488);color:#fff;
    box-shadow:0 4px 15px rgba(16,185,129,.2)}
.btn-primary:hover{transform:translateY(-1px);box-shadow:0 6px 18px rgba(16,185,129,.3)}
.btn-outline{background:transparent;border:1px solid #10b981;color:#10b981}
.btn-outline:hover{background:rgba(16,185,129,.08)}
.admin-link{position:absolute;top:12px;right:12px;color:#86efac;font-size:11px;
    text-decoration:none;background:rgba(255,255,255,.07);padding:5px 10px;
    border-radius:14px;display:flex;align-items:center;gap:5px}
.admin-link:hover{color:#f0fdf4;background:rgba(255,255,255,.1)}
.info-text{color:#86efac;font-size:11px;margin-top:12px;line-height:1.3;text-align:center;padding:0 8px}
.footer{text-align:center;margin-top:20px;padding-top:12px;border-top:1px solid rgba(255,255,255,.05);
    color:#86efac;font-size:10px}
.copy-indicator{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);
    background:rgba(30,58,45,.9);padding:10px 20px;border-radius:8px;border:1px solid #10b981;
    color:#10b981;font-size:13px;z-index:1000;display:none}
@keyframes spin{to{transform:rotate(360deg)}}
.loading{display:inline-block;width:16px;height:16px;border:2px solid rgba(255,255,255,.3);
    border-radius:50%;border-top-color:#10b981;animation:spin 1s ease-in-out infinite}
</style>
</head>
<body>
<a href="/admin" class="admin-link"><i class="fas fa-lock"></i> Admin</a>
<div class="auth-card">
    <img src="https://i.pinimg.com/originals/fe/7d/22/fe7d22e8088f2585aac9eb3c3bd6d62e.jpg"
         alt="Security" class="header-image">
    <div class="logo"><h1>Secure Access</h1><p>Device verification system</p></div>
    <div class="device-id-container">
        <span class="device-id-label">DEVICE ID (click to copy)</span>
        <div class="device-id" id="devId">{{ device_id }}</div>
    </div>
    {% if status == "pending" %}
    <div class="status-container">
        <div class="status-icon status-pending"><i class="fas fa-clock"></i></div>
        <div class="status-title status-pending">Pending</div>
        <p class="status-message">Awaiting admin approval. Contact with Device ID.</p>
    </div>
    <a href="https://www.facebook.com/profile.php?id=61577314876827" class="btn btn-outline">
        <i class="fas fa-headset"></i> Contact Admin</a>
    {% elif status == "approved" %}
    <div class="status-container">
        <div class="status-icon status-approved"><i class="fas fa-check"></i></div>
        <div class="status-title status-approved">Approved</div>
        <p class="status-message">Access granted. Redirecting...</p>
    </div>
    <a href="/dashboard" class="btn btn-primary" id="dashboardBtn">
        <i class="fas fa-rocket"></i> Dashboard</a>
    {% elif status == "rejected" %}
    <div class="status-container">
        <div class="status-icon status-rejected"><i class="fas fa-times"></i></div>
        <div class="status-title status-rejected">Denied</div>
        <p class="status-message">Access rejected. Contact support.</p>
    </div>
    <a href="https://www.facebook.com/profile.php?id=100088520533630" class="btn btn-outline">
        <i class="fas fa-headset"></i> Support</a>
    {% else %}
    <form method="POST" id="approvalForm">
        <button type="submit" class="btn btn-primary" id="submitBtn">
            <i class="fas fa-paper-plane"></i> Request Access</button>
    </form>
    <p class="info-text"><i class="fas fa-info-circle"></i> Save Device ID. Clearing data revokes access.</p>
    {% endif %}
    <div class="footer">Secure Access &copy; 2026</div>
</div>
<div class="copy-indicator" id="copyIndicator">Copied!</div>
<script>
{% if status == "approved" %}
setTimeout(() => document.getElementById('dashboardBtn').click(), 1200);
{% endif %}
document.getElementById('devId')?.addEventListener('click', function() {
    navigator.clipboard.writeText(this.textContent).then(() => {
        const i = document.getElementById('copyIndicator');
        i.style.display = 'block';
        setTimeout(() => i.style.display = 'none', 1500);
    });
});
document.getElementById('approvalForm')?.addEventListener('submit', function() {
    const b = document.getElementById('submitBtn');
    b.innerHTML = '<span class="loading"></span> Processing';
    b.disabled = true;
});
</script>
</body>
</html>
"""

# Dashboard — NOTE: server URLs ab /proxy/ aur /frame/ hain
MODERN_DASHBOARD = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no">
<title>Server Dashboard</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
*{margin:0;padding:0;box-sizing:border-box;-webkit-tap-highlight-color:transparent}
body{font-family:'Inter',-apple-system,BlinkMacSystemFont,sans-serif;
    background:linear-gradient(135deg,#0a1a0f 0%,#0c2c1a 100%);color:#fff;
    min-height:100vh;overflow-x:hidden;font-size:14px;line-height:1.4}
.container{max-width:100%;min-height:100vh;padding:10px;padding-bottom:60px}
.app-header{background:rgba(18,38,24,.95);backdrop-filter:blur(10px);padding:12px 15px;
    border-radius:16px;margin-bottom:12px;border:1px solid rgba(76,175,80,.2);
    box-shadow:0 4px 15px rgba(0,20,10,.2)}
.header-content{display:flex;justify-content:space-between;align-items:center}
.logo{display:flex;align-items:center;gap:8px}
.logo i{font-size:20px;color:#4caf50;background:rgba(76,175,80,.1);padding:8px;border-radius:12px}
.logo h1{font-size:16px;font-weight:600;color:#4caf50}
.status-indicator{display:flex;align-items:center;gap:6px;font-size:11px;color:#a5d6a7;
    background:rgba(76,175,80,.1);padding:5px 10px;border-radius:15px}
.status-dot{width:6px;height:6px;border-radius:50%;background:#4caf50;animation:pulse 2s infinite}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
.section-title{font-size:14px;margin:15px 0 10px;color:#e8f5e9;display:flex;align-items:center;gap:6px}
.servers-grid{display:grid;gap:12px}
.server-card-container{background:rgba(30,50,35,.8);border-radius:16px;overflow:hidden;
    border:1px solid rgba(76,175,80,.15);box-shadow:0 5px 15px rgba(0,0,0,.1);
    transition:all .2s ease;margin-bottom:8px}
.server-card-container:hover{transform:translateY(-2px);border-color:rgba(76,175,80,.3);
    box-shadow:0 8px 20px rgba(76,175,80,.2)}
.card-banner{height:80px;position:relative;overflow:hidden}
.gif-overlay{position:absolute;inset:0;background-size:cover;background-position:center}
.server-card-container[data-server="cookie"] .gif-overlay{
    background-image:url('https://i.pinimg.com/originals/5e/16/e3/5e16e3ab2987659e0b58baebb227162e.gif')}
.server-card-container[data-server="endtoend"] .gif-overlay{
    background-image:url('https://i.pinimg.com/originals/80/b1/cf/80b1cf27df714a3ba0da909fd3f3f221.gif')}
.server-card-container[data-server="whatsapp"] .gif-overlay{
    background-image:url('https://i.pinimg.com/originals/64/9c/66/649c668b6c1208cce1c7da2b539f8d72.gif')}
.banner-overlay{position:absolute;bottom:0;left:0;right:0;
    background:linear-gradient(transparent,rgba(0,0,0,.7));padding:8px 12px;
    display:flex;justify-content:space-between;align-items:center}
.banner-title h3{font-size:14px;color:#fff;font-weight:600;text-shadow:0 1px 3px rgba(0,0,0,.5)}
.banner-badge{background:rgba(76,175,80,.9);color:#fff;padding:5px 10px;border-radius:12px;
    font-size:11px;font-weight:500;border:1px solid rgba(255,255,255,.2);cursor:pointer}
.banner-badge:hover{background:rgba(102,187,106,.9)}
.server-card{padding:12px}
.card-header{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.server-icon{width:40px;height:40px;border-radius:10px;display:flex;align-items:center;
    justify-content:center;font-size:18px;background:rgba(0,0,0,.2);border:1px solid rgba(255,255,255,.1)}
.server-card-container[data-server="cookie"] .server-icon{color:#ff9800;background:rgba(255,152,0,.1)}
.server-card-container[data-server="endtoend"] .server-icon{color:#9c27b0;background:rgba(156,39,176,.1)}
.server-card-container[data-server="whatsapp"] .server-icon{color:#25d366;background:rgba(37,211,102,.1)}
.card-header h3{font-size:15px;flex:1;color:#fff;font-weight:500}
.status-badge{padding:4px 8px;border-radius:10px;font-size:10px;font-weight:500;
    background:rgba(0,0,0,.2);border:1px solid rgba(255,255,255,.1)}
.status-badge.online{color:#4caf50}
.status-badge.offline{color:#ff9800}
.card-body{margin-bottom:12px}
.server-description{font-size:12px;color:rgba(255,255,255,.8);line-height:1.4;
    margin-bottom:10px;padding:10px;background:rgba(0,0,0,.15);border-radius:10px;
    border:1px solid rgba(255,255,255,.05)}
.server-stats{display:flex;gap:8px;flex-wrap:wrap}
.stat{display:flex;align-items:center;gap:5px;color:rgba(255,255,255,.7);font-size:11px;
    background:rgba(0,0,0,.15);padding:5px 8px;border-radius:8px;border:1px solid rgba(255,255,255,.05)}
.stat i{font-size:11px;color:#4caf50}
.server-btn{background:linear-gradient(135deg,#2e7d32,#4caf50);color:#fff;border:none;
    padding:10px 15px;border-radius:12px;font-size:13px;font-weight:500;cursor:pointer;
    display:flex;align-items:center;justify-content:center;gap:6px;width:100%;
    transition:all .2s ease;position:relative;overflow:hidden;
    box-shadow:0 3px 10px rgba(76,175,80,.3);border:1px solid rgba(255,255,255,.1)}
.server-btn:hover{background:linear-gradient(135deg,#388e3c,#66bb6a);
    transform:translateY(-1px);box-shadow:0 5px 15px rgba(76,175,80,.4)}
.owner-section{margin-top:20px}
.owner-card{background:linear-gradient(135deg,rgba(27,94,32,.2),rgba(56,142,60,.15));
    border-radius:16px;padding:15px;border:1px solid rgba(76,175,80,.2)}
.owner-header{display:flex;align-items:center;gap:12px;margin-bottom:12px}
.owner-avatar{position:relative;width:50px;height:50px}
.owner-avatar i{font-size:50px;color:#4caf50}
.badge{position:absolute;bottom:-2px;right:-2px;background:linear-gradient(135deg,#ff9800,#ffb74d);
    color:#fff;width:20px;height:20px;border-radius:50%;display:flex;align-items:center;
    justify-content:center;font-size:9px;border:2px solid rgba(30,50,35,.9)}
.owner-info h3{font-size:16px;color:#fff;margin-bottom:4px}
.owner-tag{display:flex;align-items:center;gap:4px;color:#4caf50;font-size:11px;
    background:rgba(76,175,80,.1);padding:3px 8px;border-radius:10px}
.owner-description{font-size:13px;color:rgba(255,255,255,.8);margin-bottom:15px;
    line-height:1.4;padding:12px;background:rgba(0,0,0,.15);border-radius:12px;
    border:1px solid rgba(255,255,255,.05)}
.highlight{color:#4caf50;font-weight:600}
.owner-details{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));
    gap:8px;margin-bottom:15px}
.detail{display:flex;align-items:center;gap:6px;padding:8px;background:rgba(0,0,0,.15);
    border-radius:10px;font-size:11px;border:1px solid rgba(255,255,255,.05)}
.detail i{color:#4caf50;font-size:12px}
.social-links{display:flex;gap:8px;justify-content:center}
.social-btn{width:35px;height:35px;border-radius:50%;border:none;background:rgba(255,255,255,.08);
    color:#c8e6c9;font-size:13px;cursor:pointer;display:flex;align-items:center;
    justify-content:center;transition:all .2s}
.social-btn:hover{background:rgba(76,175,80,.25);transform:translateY(-2px)}
.app-footer{position:fixed;bottom:0;left:0;right:0;background:rgba(18,38,24,.95);
    backdrop-filter:blur(10px);padding:10px 15px;border-top:1px solid rgba(76,175,80,.15);
    z-index:100}
.footer-content{text-align:center;color:#a5d6a7;font-size:11px}
.toast{position:fixed;bottom:60px;left:50%;transform:translateX(-50%) translateY(100px);
    background:rgba(30,50,35,.95);backdrop-filter:blur(15px);padding:10px 15px;
    border-radius:12px;box-shadow:0 5px 20px rgba(0,20,10,.3);opacity:0;
    transition:all .3s ease;z-index:1000;border-left:3px solid #4caf50;display:none;
    max-width:90%;font-size:12px;border:1px solid rgba(255,255,255,.1)}
.toast.show{transform:translateX(-50%) translateY(0);opacity:1;display:block}
.toast-content{display:flex;align-items:center;gap:8px}
.toast-content i{color:#4caf50;font-size:14px}
.fab{position:fixed;bottom:65px;right:15px;width:40px;height:40px;border-radius:50%;
    background:linear-gradient(135deg,#2e7d32,#4caf50);color:#fff;border:none;
    display:flex;align-items:center;justify-content:center;font-size:16px;cursor:pointer;
    box-shadow:0 4px 15px rgba(76,175,80,.4);z-index:99;transition:all .2s}
.fab:hover{transform:scale(1.05)}
</style>
</head>
<body>
<div class="container">
    <header class="app-header">
        <div class="header-content">
            <div class="logo"><i class="fas fa-server"></i><h1>Server Control</h1></div>
            <div class="status-indicator"><span class="status-dot"></span><span>Online</span></div>
        </div>
    </header>

    <h2 class="section-title"><i class="fas fa-th"></i> Servers</h2>
    <div class="servers-grid">

        <!-- Cookie Server -->
        <div class="server-card-container" data-server="cookie">
            <div class="card-banner">
                <div class="gif-overlay"></div>
                <div class="banner-overlay">
                    <div class="banner-title"><h3>Cookie Server</h3></div>
                    <div class="banner-badge" data-url="/proxy/cookie/">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fas fa-cookie-bite"></i></div>
                    <h3>Cookie Server</h3>
                    <span class="status-badge offline">24/7</span>
                </div>
                <div class="card-body">
                    <p class="server-description">Hi! This is Cookie Server — Offline 24/7</p>
                    <div class="server-stats">
                        <div class="stat"><i class="fas fa-bolt"></i><span>Fast</span></div>
                        <div class="stat"><i class="fas fa-shield-alt"></i><span>Secure</span></div>
                    </div>
                </div>
                <button class="server-btn open-server-btn" data-url="/proxy/cookie/">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>

        <!-- End To End -->
        <div class="server-card-container" data-server="endtoend">
            <div class="card-banner">
                <div class="gif-overlay"></div>
                <div class="banner-overlay">
                    <div class="banner-title"><h3>End To End Server</h3></div>
                    <div class="banner-badge" data-url="/frame/endtoend">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fas fa-exchange-alt"></i></div>
                    <h3>End To End Server</h3>
                    <span class="status-badge online">Active</span>
                </div>
                <div class="card-body">
                    <p class="server-description">Hi! This is End To End Server for Inbox / Group</p>
                    <div class="server-stats">
                        <div class="stat"><i class="fas fa-comments"></i><span>Groups</span></div>
                        <div class="stat"><i class="fas fa-inbox"></i><span>Inbox</span></div>
                    </div>
                </div>
                <button class="server-btn open-server-btn" data-url="/frame/endtoend">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>

        <!-- WhatsApp -->
        <div class="server-card-container" data-server="whatsapp">
            <div class="card-banner">
                <div class="gif-overlay"></div>
                <div class="banner-overlay">
                    <div class="banner-title"><h3>WhatsApp Server</h3></div>
                    <div class="banner-badge" data-url="/proxy/whatsapp/">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fab fa-whatsapp"></i></div>
                    <h3>WhatsApp Server</h3>
                    <span class="status-badge offline">24/7</span>
                </div>
                <div class="card-body">
                    <p class="server-description">Hi! This is WhatsApp Offline Server — 24/7</p>
                    <div class="server-stats">
                        <div class="stat"><i class="fas fa-clock"></i><span>24/7</span></div>
                        <div class="stat"><i class="fas fa-mobile-alt"></i><span>Mobile</span></div>
                    </div>
                </div>
                <button class="server-btn open-server-btn" data-url="/proxy/whatsapp/">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>
    </div>

    <div class="owner-section">
        <h2 class="section-title"><i class="fas fa-crown"></i> Owner</h2>
        <div class="owner-card">
            <div class="owner-header">
                <div class="owner-avatar">
                    <i class="fas fa-user-circle"></i>
                    <div class="badge"><i class="fas fa-crown"></i></div>
                </div>
                <div class="owner-info">
                    <h3>APK Owner</h3>
                    <div class="owner-tag"><i class="fas fa-check-circle"></i><span>Verified</span></div>
                </div>
            </div>
            <div class="owner-body">
                <p class="owner-description">Hi, I'm <span class="highlight">Stuner</span>, the Owner of this APK.</p>
                <div class="owner-details">
                    <div class="detail"><i class="fas fa-code"></i><span>Developer</span></div>
                    <div class="detail"><i class="fas fa-server"></i><span>Server Expert</span></div>
                </div>
            </div>
            <div class="social-links">
                <button class="social-btn" data-social="github"><i class="fab fa-github"></i></button>
                <button class="social-btn" data-social="telegram"><i class="fab fa-telegram"></i></button>
                <button class="social-btn" data-social="discord"><i class="fab fa-discord"></i></button>
            </div>
        </div>
    </div>

    <button class="fab" id="refreshBtn"><i class="fas fa-sync-alt"></i></button>
    <div class="toast" id="toast">
        <div class="toast-content">
            <i class="fas fa-check-circle"></i>
            <span class="toast-message">Opening server...</span>
        </div>
    </div>
</div>

<footer class="app-footer">
    <div class="footer-content"><p>© 2026 Server Dashboard v1.6</p></div>
</footer>

<script>
function showToast(msg) {
    const t = document.getElementById('toast');
    t.querySelector('.toast-message').textContent = msg;
    t.classList.add('show');
    setTimeout(() => t.classList.remove('show'), 2000);
}

function openServer(url) {
    showToast('Opening server...');
    setTimeout(() => window.open(url, '_blank', 'noopener,noreferrer'), 400);
}

document.querySelectorAll('.server-btn, .banner-badge').forEach(el => {
    el.addEventListener('click', function(e) {
        e.stopPropagation();
        openServer(this.getAttribute('data-url'));
    });
});

document.getElementById('refreshBtn').addEventListener('click', function() {
    this.classList.add('fa-spin');
    showToast('Refreshing...');
    setTimeout(() => this.classList.remove('fa-spin'), 1000);
});

document.querySelectorAll('.social-btn').forEach(btn => {
    btn.addEventListener('click', function() {
        const s = this.getAttribute('data-social');
        const urls = {github:'https://github.com/Stuner', telegram:'https://t.me/Stuner', discord:'https://discord.gg/stuner'};
        showToast(`Opening ${s}...`);
        setTimeout(() => window.open(urls[s], '_blank'), 400);
    });
});
</script>
</body>
</html>
"""

ADMIN_PANEL_HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Admin Panel</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
    background:linear-gradient(135deg,#0a2f1d,#064e3b);color:#f0fdf4;min-height:100vh}
.container{max-width:1200px;margin:0 auto;padding:20px}
.login-wrap{display:flex;justify-content:center;align-items:center;min-height:100vh;padding:20px}
.login-card{background:rgba(30,58,45,.95);backdrop-filter:blur(10px);border-radius:16px;
    padding:30px;width:100%;max-width:420px;border:1px solid rgba(13,148,136,.3);
    box-shadow:0 15px 35px rgba(0,0,0,.25);text-align:center}
.login-image{width:100%;height:150px;object-fit:cover;border-radius:10px;margin-bottom:20px;
    border:2px solid rgba(20,83,45,.5)}
.login-card input{width:100%;padding:14px;margin:10px 0;border:1px solid rgba(13,148,136,.3);
    border-radius:8px;background:rgba(0,0,0,.2);color:#f0fdf4;font-size:14px}
.login-card input:focus{outline:none;border-color:#10b981}
.login-card button{width:100%;padding:14px;background:linear-gradient(135deg,#10b981,#0d9488);
    color:#fff;border:none;border-radius:8px;cursor:pointer;font-size:15px;font-weight:500;
    margin-top:15px}
.login-card button:hover{transform:translateY(-1px);box-shadow:0 6px 18px rgba(16,185,129,.3)}
.back-link{color:#86efac;text-decoration:none;font-size:14px;display:inline-flex;
    align-items:center;gap:8px;margin-bottom:20px}
.back-link:hover{color:#f0fdf4}
.header{text-align:center;margin-bottom:30px}
.header h1{font-size:28px;margin-bottom:8px}
.header p{color:#86efac;font-size:14px}
.section-title{font-size:20px;margin:30px 0 15px;color:#f0fdf4;padding-bottom:10px;
    border-bottom:2px solid rgba(13,148,136,.3)}
.table-container{background:rgba(30,58,45,.8);border-radius:12px;overflow:hidden;
    margin-bottom:30px;border:1px solid rgba(13,148,136,.2);box-shadow:0 8px 20px rgba(0,0,0,.15)}
table{width:100%;border-collapse:collapse}
th,td{padding:15px;text-align:left;border-bottom:1px solid rgba(255,255,255,.05)}
th{background:rgba(13,148,136,.15);color:#0d9488;font-weight:600;font-size:14px}
td{color:#bbf7d0;font-size:14px}
tr:hover{background:rgba(255,255,255,.03)}
.empty-row{text-align:center;color:#86efac;font-style:italic}
.btn{padding:8px 16px;border:none;border-radius:6px;cursor:pointer;font-size:13px;
    font-weight:500;display:inline-flex;align-items:center;gap:6px;color:#fff}
.btn-approve{background:linear-gradient(135deg,#10b981,#0d9488)}
.btn-reject{background:linear-gradient(135deg,#f43f5e,#dc2626)}
.action-form{display:inline}
.action-buttons{display:flex;gap:8px}
.error{color:#f43f5e;margin:10px 0;font-size:13px}
.logout-link{float:right;color:#86efac;font-size:13px;text-decoration:none;padding:5px 10px;
    border:1px solid #86efac;border-radius:5px}
.logout-link:hover{background:rgba(134,239,172,.1)}
</style>
</head>
<body>
{% if not logged_in %}
<div class="login-wrap">
    <div class="login-card">
        <img src="https://i.pinimg.com/originals/cf/da/23/cfda23e905a14b316ca3eb230827e039.jpg"
             alt="Admin" class="login-image">
        <h1>Admin Login</h1>
        <p>Secure access control panel</p>
        {% if error %}<p class="error">{{ error }}</p>{% endif %}
        <form method="POST">
            <input type="password" name="password" placeholder="Enter admin password" required>
            <button type="submit"><i class="fas fa-sign-in-alt"></i> Login</button>
        </form>
    </div>
</div>
{% else %}
<div class="container">
    <a href="/admin/logout" class="logout-link">Logout</a>
    <a href="/" class="back-link"><i class="fas fa-arrow-left"></i> Back to Main</a>
    <div class="header">
        <h1>Admin Control Panel</h1>
        <p>Manage device authorizations</p>
    </div>

    <h2 class="section-title">⏳ Pending ({{ pending|length }})</h2>
    <div class="table-container"><table>
        <thead><tr><th>Device ID</th><th>Actions</th></tr></thead>
        <tbody>
        {% for device in pending %}
        <tr>
            <td>{{ device }}</td>
            <td><div class="action-buttons">
                <form method="POST" action="/admin/approve" class="action-form">
                    <input type="hidden" name="device_id" value="{{ device }}">
                    <input type="hidden" name="csrf" value="{{ csrf_token }}">
                    <button class="btn btn-approve"><i class="fas fa-check"></i> Approve</button>
                </form>
                <form method="POST" action="/admin/reject" class="action-form">
                    <input type="hidden" name="device_id" value="{{ device }}">
                    <input type="hidden" name="csrf" value="{{ csrf_token }}">
                    <button class="btn btn-reject"><i class="fas fa-times"></i> Reject</button>
                </form>
            </div></td>
        </tr>
        {% else %}
        <tr><td colspan="2" class="empty-row">No pending devices</td></tr>
        {% endfor %}
        </tbody>
    </table></div>

    <h2 class="section-title">✅ Approved ({{ approved|length }})</h2>
    <div class="table-container"><table>
        <thead><tr><th>Device ID</th><th>Actions</th></tr></thead>
        <tbody>
        {% for device in approved %}
        <tr>
            <td>{{ device }}</td>
            <td>
                <form method="POST" action="/admin/reject" class="action-form">
                    <input type="hidden" name="device_id" value="{{ device }}">
                    <input type="hidden" name="csrf" value="{{ csrf_token }}">
                    <button class="btn btn-reject"><i class="fas fa-ban"></i> Revoke</button>
                </form>
            </td>
        </tr>
        {% else %}
        <tr><td colspan="2" class="empty-row">No approved devices</td></tr>
        {% endfor %}
        </tbody>
    </table></div>

    <h2 class="section-title">❌ Rejected ({{ rejected|length }})</h2>
    <div class="table-container"><table>
        <thead><tr><th>Device ID</th><th>Actions</th></tr></thead>
        <tbody>
        {% for device in rejected %}
        <tr>
            <td>{{ device }}</td>
            <td>
                <form method="POST" action="/admin/approve" class="action-form">
                    <input type="hidden" name="device_id" value="{{ device }}">
                    <input type="hidden" name="csrf" value="{{ csrf_token }}">
                    <button class="btn btn-approve"><i class="fas fa-check"></i> Approve</button>
                </form>
            </td>
        </tr>
        {% else %}
        <tr><td colspan="2" class="empty-row">No rejected devices</td></tr>
        {% endfor %}
        </tbody>
    </table></div>
</div>
{% endif %}
</body>
</html>
"""

# ================= ROUTES =================

@app.route("/", methods=["GET", "POST"])
def index():
    device_id = request.cookies.get("device_id")
    needs_cookie = not device_id
    if not device_id:
        device_id = uuid.uuid4().hex[:16]

    if request.method == "POST":
        with cleanup_lock:
            if (device_id not in approved_data["approved"] and
                device_id not in approved_data["pending"] and
                device_id not in approved_data["rejected"]):
                approved_data["pending"].append(device_id)
                save_data()
        resp = make_response(redirect(url_for("index")))
        resp.set_cookie("device_id", device_id, max_age=60*60*24*365,
                        httponly=True, samesite="Lax")
        return resp

    if device_id in approved_data["approved"]:
        status = "approved"
    elif device_id in approved_data["pending"]:
        status = "pending"
    elif device_id in approved_data["rejected"]:
        status = "rejected"
    else:
        status = "new"

    resp = make_response(render_template_string(
        APPROVAL_PAGE, device_id=device_id, status=status))
    if needs_cookie:
        resp.set_cookie("device_id", device_id, max_age=60*60*24*365,
                        httponly=True, samesite="Lax")
    return resp


@app.route("/dashboard")
def dashboard():
    device_id = request.cookies.get("device_id")
    if not device_id or device_id not in approved_data["approved"]:
        return redirect("/")
    return render_template_string(MODERN_DASHBOARD)


# ================= ADMIN ROUTES =================

@app.route("/admin", methods=["GET", "POST"])
def admin_panel():
    if request.method == "POST" and "password" in request.form:
        if request.form.get("password") == ADMIN_PASSWORD:
            session["is_admin"] = True
            session.permanent = True
            return redirect(url_for("admin_panel"))
        return render_template_string(ADMIN_PANEL_HTML, logged_in=False,
                                      error="Invalid password")
    if not session.get("is_admin"):
        return render_template_string(ADMIN_PANEL_HTML, logged_in=False)
    return render_template_string(
        ADMIN_PANEL_HTML, logged_in=True,
        pending=approved_data["pending"],
        approved=approved_data["approved"],
        rejected=approved_data["rejected"],
    )


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect(url_for("admin_panel"))


@app.route("/admin/approve", methods=["POST"])
@admin_required
@csrf_protect
def admin_approve():
    device_id = request.form.get("device_id", "").strip()
    if device_id:
        with cleanup_lock:
            if device_id in approved_data["pending"]:
                approved_data["pending"].remove(device_id)
            if device_id in approved_data["rejected"]:
                approved_data["rejected"].remove(device_id)
            if device_id not in approved_data["approved"]:
                approved_data["approved"].append(device_id)
            save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/reject", methods=["POST"])
@admin_required
@csrf_protect
def admin_reject():
    device_id = request.form.get("device_id", "").strip()
    if device_id:
        with cleanup_lock:
            if device_id in approved_data["pending"]:
                approved_data["pending"].remove(device_id)
            if device_id in approved_data["approved"]:
                approved_data["approved"].remove(device_id)
            if device_id not in approved_data["rejected"]:
                approved_data["rejected"].append(device_id)
            save_data()
    return redirect(url_for("admin_panel"))


# ================= PROXY & FRAME ROUTES =================

@app.route("/proxy/<server>", defaults={"subpath": ""}, methods=["GET", "POST"])
@app.route("/proxy/<server>/<path:subpath>", methods=["GET", "POST"])
def proxy(server, subpath):
    if not is_device_approved():
        return Response(
            "<h1>403 — Unauthorized</h1><p>Device approved nahi hai.</p>",
            status=403, mimetype="text/html")
    if server not in SERVER_BACKENDS:
        return Response("Unknown server", status=404)

    backend = SERVER_BACKENDS[server]
    target = f"{backend}/{subpath}" if subpath else backend.rstrip("/") + "/"
    if request.query_string:
        target += "?" + request.query_string.decode()

    try:
        resp = requests.request(
            method=request.method,
            url=target,
            headers={k: v for k, v in request.headers.items()
                     if k.lower() not in ("host", "connection",
                                          "accept-encoding", "content-length")},
            data=request.get_data(),
            allow_redirects=False,
            timeout=60,
        )
    except requests.RequestException as e:
        return Response(f"Backend error: {e}", status=502)

    out_headers = []
    for k, v in resp.headers.items():
        kl = k.lower()
        if kl in ("content-encoding", "content-length",
                  "transfer-encoding", "connection"):
            continue
        if kl == "location":
            v = v.replace(backend, f"/proxy/{server}")
        if kl == "set-cookie":
            v = re.sub(r';\s*domain=[^;]+', '', v, flags=re.I)
        out_headers.append((k, v))

    content = resp.content
    ct = resp.headers.get("content-type", "").lower()
    if any(t in ct for t in ("text/html", "text/css", "javascript")):
        try:
            text = content.decode("utf-8", errors="ignore")
            text = text.replace(backend, f"/proxy/{server}")
            content = text.encode("utf-8")
        except Exception:
            pass

    return Response(content, status=resp.status_code, headers=out_headers)


@app.route("/frame/<server>")
def frame(server):
    if not is_device_approved():
        return Response("403 — Unauthorized", status=403)
    if server not in SERVER_BACKENDS:
        return Response("Unknown server", status=404)
    return f"""
    <!DOCTYPE html><html><head><title>Loading...</title>
    <style>body{{margin:0;padding:0;background:#0a1a0f}}
    iframe{{width:100%;height:100vh;border:none}}</style></head>
    <body><iframe src="{SERVER_BACKENDS[server]}"
        allow="clipboard-write; clipboard-read"
        referrerpolicy="no-referrer"></iframe></body></html>
    """


# ================= MAIN =================

if __name__ == "__main__":
    print("=" * 55)
    print("🚀 STUNER DASHBOARD — Starting")
    print("=" * 55)
    print(f"🌐 Main URL:    http://127.0.0.1:5000")
    print(f"🔧 Admin Panel: http://127.0.0.1:5000/admin")
    print(f"🔑 Admin Pass:  {ADMIN_PASSWORD}")
    print()
    print("📋 Flow: User → Approval → Dashboard → Proxy")
    print("⚠️  Production me SECRET_KEY & ADMIN_PASSWORD env me set karo")
    print("⚠️  Production me debug=False karo")
    print("=" * 55)
    app.run(host="0.0.0.0", port=5000, debug=True)
