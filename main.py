import os
import re
import json
import uuid
import time
import random
import string
import hashlib
import threading
from functools import wraps

import requests
from flask import (
    Flask, request, redirect, url_for, render_template_string,
    make_response, session, Response, jsonify
)

app = Flask(__name__)

# ================= CONFIGURATION =================
app.secret_key = os.environ.get('SECRET_KEY') or 'prince-vps-secret-' + ''.join(random.choices(string.ascii_letters + string.digits, k=32))
app.permanent_session_lifetime = 60 * 60 * 24 * 7  # 7 days admin session

ADMIN_PASSWORD = os.environ.get('ADMIN_PASSWORD', "STUN3R_X_FAIZU")
DATA_FILE = os.environ.get('DATA_FILE', "session.json")

# Backend server URLs (Asli URLs hidden rahenge)
SERVER_BACKENDS = {
    "cookie":   "http://prem-eu3.bot-hosting.net:20946",
    "endtoend": "https://stunere2e.streamlit.app",
    "whatsapp": "https://multi-me-uswr-kruga-dateand11-aug.onrender.com",
}

SERVER_LABELS = {
    "cookie": "Cookie Server",
    "endtoend": "End To End Server",
    "whatsapp": "WhatsApp Server",
}

ONLINE_WINDOW_SECONDS = 120  # 2 min active = Online
cleanup_lock = threading.RLock()

# ================= DATA MANAGEMENT =================

def default_data():
    return {
        "approved": {},   # device_id -> {name, approved_at, expires_at, key_used, last_seen}
        "pending": {},    # device_id -> {name, key, requested_at}
        "rejected": {},   # device_id -> {name, rejected_at}
        "keys": {},       # key_code -> {duration_seconds, created_at, expires_at, used_by, used_by_name, used_at}
        "announcement": "Welcome to Prince-Vps Panel! 🚀",
        "logs": []        # [{time, device_id, name, action, detail}]
    }

def load_data():
    data = default_data()
    files_to_try = [DATA_FILE, "approved_data.json"]
    for fname in files_to_try:
        if os.path.exists(fname):
            try:
                with open(fname, "r", encoding="utf-8") as f:
                    raw = json.load(f)

                # Approved migration
                if isinstance(raw.get("approved"), list):
                    for did in raw["approved"]:
                        data["approved"][did] = {
                            "name": "Legacy User",
                            "approved_at": time.time(),
                            "expires_at": None,
                            "key_used": "",
                            "last_seen": 0
                        }
                elif isinstance(raw.get("approved"), dict):
                    for did, val in raw["approved"].items():
                        if isinstance(val, dict):
                            data["approved"][did] = {
                                "name": val.get("name", "User"),
                                "approved_at": val.get("approved_at", time.time()),
                                "expires_at": val.get("expires_at"),
                                "key_used": val.get("key_used", ""),
                                "last_seen": val.get("last_seen", 0)
                            }
                        else:
                            data["approved"][did] = {
                                "name": str(val),
                                "approved_at": time.time(),
                                "expires_at": None,
                                "key_used": "",
                                "last_seen": 0
                            }

                # Pending migration
                if isinstance(raw.get("pending"), list):
                    for did in raw["pending"]:
                        data["pending"][did] = {"name": "Pending User", "key": "", "requested_at": time.time()}
                elif isinstance(raw.get("pending"), dict):
                    for did, val in raw["pending"].items():
                        data["pending"][did] = val if isinstance(val, dict) else {"name": str(val), "key": "", "requested_at": time.time()}

                # Rejected migration
                if isinstance(raw.get("rejected"), list):
                    for did in raw["rejected"]:
                        data["rejected"][did] = {"name": "Rejected User", "rejected_at": time.time()}
                elif isinstance(raw.get("rejected"), dict):
                    for did, val in raw["rejected"].items():
                        data["rejected"][did] = val if isinstance(val, dict) else {"name": str(val), "rejected_at": time.time()}

                if isinstance(raw.get("keys"), dict):
                    data["keys"] = raw["keys"]
                if isinstance(raw.get("logs"), list):
                    data["logs"] = raw["logs"][-300:]
                if "announcement" in raw:
                    data["announcement"] = raw["announcement"]
                break
            except Exception as e:
                print(f"Load error from {fname}: {e}")
    return data

def save_data():
    with cleanup_lock:
        tmp = DATA_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(approved_data, f, indent=4)
            os.replace(tmp, DATA_FILE)
        except Exception as e:
            print(f"Error saving data: {e}")

approved_data = load_data()

def add_log(device_id, action, detail=""):
    with cleanup_lock:
        name = "Unknown"
        if device_id in approved_data["approved"]:
            name = approved_data["approved"][device_id].get("name", "User")
        elif device_id in approved_data["pending"]:
            name = approved_data["pending"][device_id].get("name", "User")
        approved_data["logs"].append({
            "time": time.time(),
            "device_id": device_id,
            "name": name,
            "action": action,
            "detail": detail
        })
        approved_data["logs"] = approved_data["logs"][-300:]
        save_data()

def cleanup_expired():
    """Expired approvals aur keys ko auto-remove karta hai"""
    now = time.time()
    changed = False
    with cleanup_lock:
        expired_devices = []
        for did, info in list(approved_data["approved"].items()):
            exp = info.get("expires_at")
            if exp is not None and now >= exp:
                expired_devices.append((did, info.get("name", "User")))
                del approved_data["approved"][did]
                changed = True

        expired_keys = []
        for k, kinfo in list(approved_data["keys"].items()):
            kexp = kinfo.get("expires_at")
            if kexp is not None and now >= kexp:
                expired_keys.append(k)
                del approved_data["keys"][k]
                changed = True

        if changed:
            for did, name in expired_devices:
                approved_data["logs"].append({
                    "time": now,
                    "device_id": did,
                    "name": name,
                    "action": "AUTO_EXPIRED",
                    "detail": "Approval time expired & removed"
                })
            for k in expired_keys:
                approved_data["logs"].append({
                    "time": now,
                    "device_id": "-",
                    "name": "System",
                    "action": "KEY_EXPIRED",
                    "detail": f"Key {k} expired & removed"
                })
            save_data()

def background_cleaner():
    while True:
        try:
            cleanup_expired()
        except Exception as e:
            print(f"Cleaner error: {e}")
        time.sleep(30)

threading.Thread(target=background_cleaner, daemon=True).start()

def get_device_id():
    did = request.cookies.get("device_id")
    if not did:
        fp = f"{request.headers.get('User-Agent','')}|{request.headers.get('Accept-Language','')}|{uuid.getnode()}"
        did = hashlib.sha256(fp.encode()).hexdigest()[:16]
    return did

def is_device_approved():
    cleanup_expired()
    did = request.cookies.get("device_id")
    if not did or did not in approved_data["approved"]:
        return False
    info = approved_data["approved"][did]
    if info.get("expires_at") and time.time() >= info["expires_at"]:
        return False
    with cleanup_lock:
        approved_data["approved"][did]["last_seen"] = time.time()
    return True

def remaining_time_text(expires_at):
    if not expires_at:
        return "Lifetime Access"
    rem = int(expires_at - time.time())
    if rem <= 0:
        return "Expired"
    days = rem // 86400
    hours = (rem % 86400) // 3600
    mins = (rem % 3600) // 60
    secs = rem % 60
    if days > 0:
        return f"{days}d {hours}h {mins}m"
    elif hours > 0:
        return f"{hours}h {mins}m {secs}s"
    else:
        return f"{mins}m {secs}s"

def admin_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return redirect(url_for("admin_panel"))
        return f(*args, **kwargs)
    return wrapper

# ================= HTML TEMPLATES =================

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
    background:linear-gradient(135deg,#0a2f1d,#064e3b);color:#f0fdf4;min-height:100vh;overflow-x:hidden}
.announce-bar{background:linear-gradient(90deg,#f59e0b,#d97706);color:#000;padding:10px 15px;
    text-align:center;font-weight:600;font-size:13px;box-shadow:0 4px 12px rgba(0,0,0,.3)}
.container{max-width:100%;min-height:calc(100vh - 40px);padding:15px;display:flex;
    align-items:center;justify-content:center}
.auth-card{background:rgba(30,58,45,.95);backdrop-filter:blur(10px);border-radius:16px;
    padding:20px;width:100%;max-width:400px;border:1px solid rgba(13,148,136,.3);
    box-shadow:0 12px 30px rgba(0,0,0,.25)}
.header-image{width:100%;height:130px;object-fit:cover;border-radius:12px;margin-bottom:15px;
    border:2px solid rgba(20,83,45,.5)}
.logo{text-align:center;margin-bottom:15px}
.logo h1{font-size:20px;font-weight:600;margin-bottom:4px}
.logo p{color:#86efac;font-size:12px}
.device-id-container{background:rgba(13,148,136,.1);border:1px solid rgba(13,148,136,.2);
    border-radius:10px;padding:12px;margin:12px 0}
.device-id-label{display:block;font-size:11px;color:#0d9488;margin-bottom:5px;font-weight:500}
.device-id{font-family:monospace;font-size:13px;font-weight:500;color:#bbf7d0;
    word-break:break-all;padding:6px 10px;background:rgba(0,0,0,.15);border-radius:6px;
    border-left:3px solid #10b981;cursor:pointer}
.status-container{margin:15px 0;padding:12px;border-radius:10px;background:rgba(255,255,255,.03);
    text-align:center}
.status-icon{font-size:24px;margin-bottom:8px}
.status-title{font-size:16px;font-weight:600;margin-bottom:6px}
.status-pending{color:#f59e0b}
.status-approved{color:#10b981}
.status-rejected{color:#f43f5e}
.status-message{color:#bbf7d0;line-height:1.4;font-size:13px;opacity:.9}
.timer-badge{display:inline-block;margin-top:8px;padding:5px 12px;border-radius:20px;
    background:rgba(16,185,129,.15);border:1px solid #10b981;color:#6ee7b7;font-size:12px;font-weight:600}
.input-field{width:100%;padding:12px 14px;margin:6px 0;border:1px solid rgba(13,148,136,.4);
    border-radius:8px;background:rgba(0,0,0,.25);color:#fff;font-size:14px}
.input-field:focus{outline:none;border-color:#10b981}
.input-label{font-size:12px;color:#86efac;display:block;margin-top:8px;font-weight:500}
.btn{display:flex;align-items:center;justify-content:center;gap:8px;padding:12px 18px;
    border-radius:8px;font-size:14px;font-weight:500;cursor:pointer;transition:all .2s;
    width:100%;border:none;margin:8px 0;text-decoration:none}
.btn-primary{background:linear-gradient(135deg,#10b981,#0d9488);color:#fff;
    box-shadow:0 4px 15px rgba(16,185,129,.2)}
.btn-outline{background:transparent;border:1px solid #10b981;color:#10b981}
.admin-link{position:absolute;top:12px;right:12px;color:#86efac;font-size:11px;text-decoration:none;
    background:rgba(255,255,255,.07);padding:5px 10px;border-radius:14px;display:flex;align-items:center;gap:5px}
.error-box{background:rgba(244,63,94,.15);border:1px solid #f43f5e;color:#fecdd3;padding:10px;
    border-radius:8px;font-size:12px;margin:10px 0;text-align:center}
.copy-indicator{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);
    background:rgba(30,58,45,.95);padding:10px 20px;border-radius:8px;border:1px solid #10b981;
    color:#10b981;font-size:13px;z-index:1000;display:none}
.footer{text-align:center;margin-top:15px;padding-top:10px;border-top:1px solid rgba(255,255,255,.05);
    color:#86efac;font-size:10px}
</style>
</head>
<body>
{% if announcement %}
<div class="announce-bar"><i class="fas fa-bullhorn"></i> {{ announcement }}</div>
{% endif %}
<a href="/admin" class="admin-link"><i class="fas fa-lock"></i> Admin</a>
<div class="container">
    <div class="auth-card">
        <img src="https://i.pinimg.com/originals/fe/7d/22/fe7d22e8088f2585aac9eb3c3bd6d62e.jpg" alt="Security" class="header-image">
        <div class="logo"><h1>Secure Access</h1><p>Device verification system</p></div>
        <div class="device-id-container">
            <span class="device-id-label">DEVICE ID (click to copy)</span>
            <div class="device-id" id="devId">{{ device_id }}</div>
        </div>

        {% if error %}
        <div class="error-box"><i class="fas fa-exclamation-triangle"></i> {{ error }}</div>
        {% endif %}

        {% if status == "pending" %}
            <div class="status-container">
                <div class="status-icon status-pending"><i class="fas fa-clock"></i></div>
                <div class="status-title status-pending">Pending Approval</div>
                <p class="status-message">Name: <b>{{ pending_name }}</b><br>Awaiting admin approval. Contact admin with your Device ID or enter a valid Key below.</p>
            </div>
            <form method="POST">
                <input type="hidden" name="action" value="key_only">
                <label class="input-label">Have a Key? Enter here to activate instantly:</label>
                <input type="text" name="key" class="input-field" placeholder="PRINCE-XXXX" required>
                <button type="submit" class="btn btn-primary"><i class="fas fa-key"></i> Activate With Key</button>
            </form>

        {% elif status == "approved" %}
            <div class="status-container">
                <div class="status-icon status-approved"><i class="fas fa-check"></i></div>
                <div class="status-title status-approved">Approved</div>
                <p class="status-message">Welcome, <b>{{ approved_name }}</b>! Access granted.</p>
                <div class="timer-badge" id="timerBadge">
                    <i class="fas fa-hourglass-half"></i> <span id="timeLeft">{{ time_left_text }}</span>
                </div>
            </div>
            <a href="/dashboard" class="btn btn-primary" id="dashboardBtn"><i class="fas fa-rocket"></i> Go To Dashboard</a>

        {% elif status == "rejected" %}
            <div class="status-container">
                <div class="status-icon status-rejected"><i class="fas fa-times"></i></div>
                <div class="status-title status-rejected">Access Denied</div>
                <p class="status-message">Your access request was rejected. Contact support.</p>
            </div>
            <a href="https://www.facebook.com/profile.php?id=100088520533630" class="btn btn-outline">
                <i class="fas fa-headset"></i> Support
            </a>

        {% else %}
            <form method="POST">
                <input type="hidden" name="action" value="request">
                <label class="input-label">Your Name:</label>
                <input type="text" name="name" class="input-field" placeholder="Enter your name" required>
                <label class="input-label">Access Key (agar hai to daalein, warna khali chhod dein):</label>
                <input type="text" name="key" class="input-field" placeholder="PRINCE-XXXX (optional)">
                <button type="submit" class="btn btn-primary"><i class="fas fa-paper-plane"></i> Send Request / Activate</button>
            </form>
        {% endif %}
        <div class="footer">Prince-Vps Secure System &copy; 2026</div>
    </div>
</div>
<div class="copy-indicator" id="copyIndicator">Copied!</div>
<script>
document.getElementById('devId')?.addEventListener('click', function() {
    navigator.clipboard.writeText(this.textContent.trim()).then(() => {
        const i = document.getElementById('copyIndicator');
        i.style.display = 'block';
        setTimeout(() => i.style.display = 'none', 1200);
    });
});
{% if status == "approved" and expires_at %}
(function(){
    let exp = {{ expires_at }};
    function tick(){
        let rem = Math.floor(exp - Date.now()/1000);
        if(rem <= 0){
            document.getElementById('timeLeft').textContent = "Expired — Reloading...";
            setTimeout(()=>location.reload(), 1500);
            return;
        }
        let d = Math.floor(rem/86400), h = Math.floor((rem%86400)/3600),
            m = Math.floor((rem%3600)/60), s = rem%60;
        let txt = d > 0 ? `${d}d ${h}h ${m}m ${s}s` : (h > 0 ? `${h}h ${m}m ${s}s` : `${m}m ${s}s`);
        document.getElementById('timeLeft').textContent = "Expires in: " + txt;
    }
    tick(); setInterval(tick, 1000);
})();
{% endif %}
</script>
</body>
</html>
"""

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
.announce-bar{background:linear-gradient(90deg,#f59e0b,#d97706);color:#000;padding:10px 15px;
    text-align:center;font-weight:600;font-size:13px}
.container{max-width:100%;min-height:100vh;padding:10px;padding-bottom:70px}
.app-header{background:rgba(18,38,24,.95);backdrop-filter:blur(10px);padding:12px 15px;
    border-radius:16px;margin-bottom:12px;border:1px solid rgba(76,175,80,.2)}
.header-content{display:flex;justify-content:space-between;align-items:center}
.logo{display:flex;align-items:center;gap:8px}
.logo i{font-size:20px;color:#4caf50;background:rgba(76,175,80,.1);padding:8px;border-radius:12px}
.logo h1{font-size:16px;font-weight:600;color:#4caf50}
.user-pill{display:flex;align-items:center;gap:6px;font-size:11px;color:#a5d6a7;
    background:rgba(76,175,80,.15);padding:5px 10px;border-radius:15px;border:1px solid rgba(76,175,80,.3)}
.user-pill .t-left{color:#6ee7b7;font-weight:600}
.section-title{font-size:14px;margin:15px 0 10px;color:#e8f5e9;display:flex;align-items:center;gap:6px}
.servers-grid{display:grid;gap:12px}
.server-card-container{background:rgba(30,50,35,.8);border-radius:16px;overflow:hidden;
    border:1px solid rgba(76,175,80,.15);box-shadow:0 5px 15px rgba(0,0,0,.1);margin-bottom:8px}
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
.banner-title h3{font-size:14px;color:#fff;font-weight:600}
.banner-badge{background:rgba(76,175,80,.9);color:#fff;padding:5px 10px;border-radius:12px;
    font-size:11px;font-weight:500;cursor:pointer}
.server-card{padding:12px}
.card-header{display:flex;align-items:center;gap:10px;margin-bottom:10px}
.server-icon{width:40px;height:40px;border-radius:10px;display:flex;align-items:center;
    justify-content:center;font-size:18px;background:rgba(0,0,0,.2)}
.card-header h3{font-size:15px;flex:1;color:#fff;font-weight:500}
.status-badge{padding:4px 8px;border-radius:10px;font-size:10px;font-weight:500;
    background:rgba(0,0,0,.2);color:#4caf50}
.server-description{font-size:12px;color:rgba(255,255,255,.8);line-height:1.4;
    margin-bottom:10px;padding:10px;background:rgba(0,0,0,.15);border-radius:10px}
.server-btn{background:linear-gradient(135deg,#2e7d32,#4caf50);color:#fff;border:none;
    padding:10px 15px;border-radius:12px;font-size:13px;font-weight:500;cursor:pointer;
    display:flex;align-items:center;justify-content:center;gap:6px;width:100%}
.owner-card{background:linear-gradient(135deg,rgba(27,94,32,.2),rgba(56,142,60,.15));
    border-radius:16px;padding:15px;border:1px solid rgba(76,175,80,.2)}
.app-footer{position:fixed;bottom:0;left:0;right:0;background:rgba(18,38,24,.95);
    padding:10px 15px;border-top:1px solid rgba(76,175,80,.15);text-align:center;
    color:#a5d6a7;font-size:11px;z-index:100}
.toast{position:fixed;bottom:65px;left:50%;transform:translateX(-50%) translateY(100px);
    background:rgba(30,50,35,.95);padding:10px 15px;border-radius:12px;opacity:0;
    transition:all .3s;z-index:1000;border-left:3px solid #4caf50;font-size:12px}
.toast.show{transform:translateX(-50%) translateY(0);opacity:1}
</style>
</head>
<body>
{% if announcement %}
<div class="announce-bar"><i class="fas fa-bullhorn"></i> {{ announcement }}</div>
{% endif %}
<div class="container">
    <header class="app-header">
        <div class="header-content">
            <div class="logo"><i class="fas fa-server"></i><h1>Prince-Vps</h1></div>
            <div class="user-pill">
                <i class="fas fa-user-check"></i>
                <span>{{ user_name }}</span> |
                <span class="t-left" id="liveTimer">{{ time_left_text }}</span>
            </div>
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
                    <div class="banner-badge" data-url="/Prince-Vps/cookie/" data-server="cookie">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fas fa-cookie-bite"></i></div>
                    <h3>Cookie Server</h3>
                    <span class="status-badge">24/7</span>
                </div>
                <p class="server-description">Hi! This is Cookie Server — Offline 24/7</p>
                <button class="server-btn open-server-btn" data-url="/Prince-Vps/cookie/" data-server="cookie">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>

        <!-- End To End Server -->
        <div class="server-card-container" data-server="endtoend">
            <div class="card-banner">
                <div class="gif-overlay"></div>
                <div class="banner-overlay">
                    <div class="banner-title"><h3>End To End Server</h3></div>
                    <div class="banner-badge" data-url="/frame/endtoend" data-server="endtoend">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fas fa-exchange-alt"></i></div>
                    <h3>End To End Server</h3>
                    <span class="status-badge">Active</span>
                </div>
                <p class="server-description">Hi! This is End To End Server for Inbox / Group</p>
                <button class="server-btn open-server-btn" data-url="/frame/endtoend" data-server="endtoend">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>

        <!-- WhatsApp Server -->
        <div class="server-card-container" data-server="whatsapp">
            <div class="card-banner">
                <div class="gif-overlay"></div>
                <div class="banner-overlay">
                    <div class="banner-title"><h3>WhatsApp Server</h3></div>
                    <div class="banner-badge" data-url="/Prince-Vps/whatsapp/" data-server="whatsapp">Open</div>
                </div>
            </div>
            <div class="server-card">
                <div class="card-header">
                    <div class="server-icon"><i class="fab fa-whatsapp"></i></div>
                    <h3>WhatsApp Server</h3>
                    <span class="status-badge">24/7</span>
                </div>
                <p class="server-description">Hi! This is WhatsApp Offline Server — 24/7</p>
                <button class="server-btn open-server-btn" data-url="/Prince-Vps/whatsapp/" data-server="whatsapp">
                    <span class="btn-text">Open Server</span>
                    <i class="fas fa-external-link-alt"></i>
                </button>
            </div>
        </div>
    </div>

    <div class="owner-section" style="margin-top:20px">
        <h2 class="section-title"><i class="fas fa-crown"></i> Owner</h2>
        <div class="owner-card">
            <h3>APK Owner — Stuner</h3>
            <p style="font-size:12px;color:#a5d6a7;margin-top:5px">Verified Developer & Server Expert</p>
        </div>
    </div>
</div>

<footer class="app-footer">
    © 2026 Prince-Vps Dashboard • All Systems Go
</footer>
<div class="toast" id="toast"><span id="toastMsg">Opening server...</span></div>

<script>
document.querySelectorAll('.server-btn, .banner-badge').forEach(el => {
    el.addEventListener('click', function(e) {
        e.stopPropagation();
        const url = this.getAttribute('data-url');
        const srv = this.getAttribute('data-server');
        fetch('/api/log_access', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({server: srv, action: 'OPEN_SERVER'})
        }).catch(()=>{});
        const t = document.getElementById('toast');
        document.getElementById('toastMsg').textContent = 'Opening server...';
        t.classList.add('show');
        setTimeout(() => t.classList.remove('show'), 1800);
        setTimeout(() => window.open(url, '_blank', 'noopener,noreferrer'), 300);
    });
});
{% if expires_at %}
(function(){
    let exp = {{ expires_at }};
    function tick(){
        let rem = Math.floor(exp - Date.now()/1000);
        if(rem <= 0){
            document.getElementById('liveTimer').textContent = "Expired";
            setTimeout(()=>location.href='/', 1200);
            return;
        }
        let d = Math.floor(rem/86400), h = Math.floor((rem%86400)/3600),
            m = Math.floor((rem%3600)/60), s = rem%60;
        let txt = d > 0 ? `${d}d ${h}h ${m}m` : (h > 0 ? `${h}h ${m}m ${s}s` : `${m}m ${s}s`);
        document.getElementById('liveTimer').textContent = "Left: " + txt;
    }
    tick(); setInterval(tick, 1000);
})();
{% endif %}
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
<title>Admin Panel — Prince-Vps</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;
    background:linear-gradient(135deg,#0a2f1d,#064e3b);color:#f0fdf4;min-height:100vh}
.container{max-width:1250px;margin:0 auto;padding:15px}
.login-wrap{display:flex;justify-content:center;align-items:center;min-height:100vh;padding:20px}
.login-card{background:rgba(30,58,45,.95);border-radius:16px;padding:30px;width:100%;
    max-width:420px;border:1px solid rgba(13,148,136,.3);text-align:center}
.login-card input{width:100%;padding:14px;margin:10px 0;border:1px solid rgba(13,148,136,.3);
    border-radius:8px;background:rgba(0,0,0,.2);color:#fff;font-size:14px}
.login-card button{width:100%;padding:14px;background:linear-gradient(135deg,#10b981,#0d9488);
    color:#fff;border:none;border-radius:8px;cursor:pointer;font-size:15px;font-weight:500;margin-top:10px}
.stats-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:15px}
.stat-box{background:rgba(30,58,45,.85);border:1px solid rgba(13,148,136,.3);border-radius:12px;
    padding:14px;text-align:center}
.stat-box .num{font-size:22px;font-weight:700;color:#10b981}
.stat-box .lbl{font-size:11px;color:#86efac;margin-top:3px}
.card{background:rgba(30,58,45,.85);border:1px solid rgba(13,148,136,.25);border-radius:12px;
    padding:15px;margin-bottom:18px}
.card h2{font-size:16px;color:#10b981;margin-bottom:10px;border-bottom:1px solid rgba(13,148,136,.3);
    padding-bottom:8px;display:flex;align-items:center;gap:8px}
table{width:100%;border-collapse:collapse;font-size:12px}
th,td{padding:9px;text-align:left;border-bottom:1px solid rgba(255,255,255,.06)}
th{color:#0d9488;font-weight:600;background:rgba(13,148,136,.1)}
.btn{padding:6px 10px;border:none;border-radius:6px;cursor:pointer;font-size:11px;
    font-weight:600;color:#fff;text-decoration:none;display:inline-flex;align-items:center;gap:4px}
.btn-approve{background:#10b981}
.btn-reject{background:#f43f5e}
.btn-key{background:#f59e0b;color:#000}
.btn-logout{background:rgba(244,63,94,.25);border:1px solid #f43f5e;color:#fecdd3}
select,input[type=text]{padding:6px 8px;border-radius:6px;border:1px solid rgba(13,148,136,.4);
    background:#0a2216;color:#fff;font-size:12px}
.top-bar{display:flex;justify-content:space-between;align-items:center;margin-bottom:15px;flex-wrap:wrap;gap:10px}
.online-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#10b981;margin-right:4px}
.offline-dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#64748b;margin-right:4px}
.badge-key{background:rgba(245,158,11,.2);color:#fbbf24;padding:2px 7px;border-radius:10px;
    font-family:monospace;font-weight:600}
.flex-row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
</style>
</head>
<body>
{% if not logged_in %}
<div class="login-wrap">
    <div class="login-card">
        <h1 style="margin-bottom:8px">Admin Login</h1>
        <p style="color:#86efac;font-size:13px;margin-bottom:15px">Prince-Vps Control Panel</p>
        {% if error %}<p style="color:#f43f5e;font-size:13px">{{ error }}</p>{% endif %}
        <form method="POST">
            <input type="password" name="password" placeholder="Enter Admin Password" required>
            <button type="submit"><i class="fas fa-sign-in-alt"></i> Login</button>
        </form>
    </div>
</div>
{% else %}
<div class="container">
    <div class="top-bar">
        <h1 style="font-size:20px"><i class="fas fa-shield-alt"></i> Prince-Vps Admin Panel</h1>
        <a href="/admin/logout" class="btn btn-logout"><i class="fas fa-sign-out-alt"></i> Logout</a>
    </div>

    <!-- Stats -->
    <div class="stats-grid">
        <div class="stat-box"><div class="num">{{ stats.online }}</div><div class="lbl">🟢 Live Online</div></div>
        <div class="stat-box"><div class="num">{{ stats.approved }}</div><div class="lbl">✅ Approved</div></div>
        <div class="stat-box"><div class="num">{{ stats.pending }}</div><div class="lbl">⏳ Pending</div></div>
        <div class="stat-box"><div class="num">{{ stats.keys }}</div><div class="lbl">🔑 Active Keys</div></div>
    </div>

    <!-- Announcement -->
    <div class="card">
        <h2><i class="fas fa-bullhorn"></i> Announcement Banner</h2>
        <form method="POST" action="/admin/announcement" class="flex-row">
            <input type="text" name="announcement" value="{{ announcement }}" style="flex:1;min-width:200px"
                   placeholder="Enter announcement message for all users...">
            <button type="submit" class="btn btn-approve"><i class="fas fa-save"></i> Update Banner</button>
        </form>
    </div>

    <!-- Generate Key -->
    <div class="card">
        <h2><i class="fas fa-key"></i> Generate Access Key</h2>
        <form method="POST" action="/admin/generate_key" class="flex-row">
            <input type="text" name="custom_key" placeholder="Custom Key (optional, e.g. PRINCE-VIP)" style="min-width:180px">
            <select name="duration">
                <option value="3600">1 Hour</option>
                <option value="21600">6 Hours</option>
                <option value="86400" selected>1 Day</option>
                <option value="604800">7 Days</option>
                <option value="2592000">30 Days</option>
                <option value="0">Lifetime</option>
            </select>
            <button type="submit" class="btn btn-key"><i class="fas fa-plus"></i> Create Key</button>
        </form>

        <div style="margin-top:12px;overflow-x:auto">
            <table>
                <thead>
                    <tr><th>Key</th><th>Duration</th><th>Status / Used By</th><th>Expires In</th><th>Action</th></tr>
                </thead>
                <tbody>
                {% for k, kinfo in keys.items() %}
                <tr>
                    <td><span class="badge-key">{{ k }}</span></td>
                    <td>{{ kinfo.duration_label }}</td>
                    <td>
                        {% if kinfo.used_by %}
                            Used by {{ kinfo.used_by_name }} ({{ kinfo.used_by }})
                        {% else %}
                            Unused
                        {% endif %}
                    </td>
                    <td>{{ kinfo.time_left }}</td>
                    <td>
                        <form method="POST" action="/admin/delete_key" style="display:inline">
                            <input type="hidden" name="key_code" value="{{ k }}">
                            <button type="submit" class="btn btn-reject">Delete</button>
                        </form>
                    </td>
                </tr>
                {% else %}
                <tr><td colspan="5" style="text-align:center;color:#86efac">No active keys</td></tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
    </div>

    <!-- Pending -->
    <div class="card">
        <h2><i class="fas fa-clock"></i> Pending Requests ({{ pending|length }})</h2>
        <div style="overflow-x:auto">
            <table>
                <thead>
                    <tr><th>Name</th><th>Device ID</th><th>Key Entered</th><th>Approve With Duration</th><th>Action</th></tr>
                </thead>
                <tbody>
                {% for did, pinfo in pending.items() %}
                <tr>
                    <td><b>{{ pinfo.name }}</b></td>
                    <td style="font-family:monospace">{{ did }}</td>
                    <td>{{ pinfo.key or "-" }}</td>
                    <td>
                        <form method="POST" action="/admin/approve" class="flex-row">
                            <input type="hidden" name="device_id" value="{{ did }}">
                            <select name="duration">
                                <option value="3600">1 Hour</option>
                                <option value="21600">6 Hours</option>
                                <option value="86400" selected>1 Day</option>
                                <option value="604800">7 Days</option>
                                <option value="2592000">30 Days</option>
                                <option value="0">Lifetime</option>
                            </select>
                            <button type="submit" class="btn btn-approve"><i class="fas fa-check"></i> Approve</button>
                        </form>
                    </td>
                    <td>
                        <form method="POST" action="/admin/reject">
                            <input type="hidden" name="device_id" value="{{ did }}">
                            <button type="submit" class="btn btn-reject"><i class="fas fa-times"></i> Reject</button>
                        </form>
                    </td>
                </tr>
                {% else %}
                <tr><td colspan="5" style="text-align:center;color:#86efac">No pending requests</td></tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
    </div>

    <!-- Approved -->
    <div class="card">
        <h2><i class="fas fa-users"></i> Approved Devices ({{ approved|length }})</h2>
        <div style="overflow-x:auto">
            <table>
                <thead>
                    <tr><th>Status</th><th>Name</th><th>Device ID</th><th>Key Used</th><th>Time Remaining</th><th>Action</th></tr>
                </thead>
                <tbody>
                {% for did, ainfo in approved.items() %}
                <tr>
                    <td>
                        {% if ainfo.is_online %}
                            <span class="online-dot"></span><b style="color:#10b981">Online</b>
                        {% else %}
                            <span class="offline-dot"></span><span style="color:#94a3b8">Offline</span>
                        {% endif %}
                    </td>
                    <td><b>{{ ainfo.name }}</b></td>
                    <td style="font-family:monospace">{{ did }}</td>
                    <td>{{ ainfo.key_used or "Manual" }}</td>
                    <td style="color:#6ee7b7;font-weight:600">{{ ainfo.time_left }}</td>
                    <td>
                        <form method="POST" action="/admin/remove">
                            <input type="hidden" name="device_id" value="{{ did }}">
                            <button type="submit" class="btn btn-reject"><i class="fas fa-trash"></i> Remove</button>
                        </form>
                    </td>
                </tr>
                {% else %}
                <tr><td colspan="6" style="text-align:center;color:#86efac">No approved devices</td></tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
    </div>

    <!-- Rejected -->
    <div class="card">
        <h2><i class="fas fa-ban"></i> Rejected ({{ rejected|length }})</h2>
        <div style="overflow-x:auto">
            <table>
                <thead><tr><th>Name</th><th>Device ID</th><th>Action</th></tr></thead>
                <tbody>
                {% for did, rinfo in rejected.items() %}
                <tr>
                    <td>{{ rinfo.name }}</td>
                    <td style="font-family:monospace">{{ did }}</td>
                    <td>
                        <form method="POST" action="/admin/approve">
                            <input type="hidden" name="device_id" value="{{ did }}">
                            <input type="hidden" name="duration" value="86400">
                            <button type="submit" class="btn btn-approve">Approve 1 Day</button>
                        </form>
                    </td>
                </tr>
                {% else %}
                <tr><td colspan="3" style="text-align:center;color:#86efac">No rejected devices</td></tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
    </div>

    <!-- Access Logs -->
    <div class="card">
        <h2><i class="fas fa-history"></i> Recent Access Logs</h2>
        <div style="overflow-x:auto">
            <table>
                <thead><tr><th>Time</th><th>Name</th><th>Device ID</th><th>Action</th><th>Detail</th></tr></thead>
                <tbody>
                {% for log in logs|reverse %}
                <tr>
                    <td>{{ log.time_str }}</td>
                    <td>{{ log.name }}</td>
                    <td style="font-family:monospace">{{ log.device_id }}</td>
                    <td><b>{{ log.action }}</b></td>
                    <td>{{ log.detail }}</td>
                </tr>
                {% else %}
                <tr><td colspan="5" style="text-align:center;color:#86efac">No logs yet</td></tr>
                {% endfor %}
                </tbody>
            </table>
        </div>
    </div>
</div>
{% endif %}
</body>
</html>
"""

# ================= USER ROUTES =================

@app.route("/", methods=["GET", "POST"])
def index():
    cleanup_expired()
    device_id = request.cookies.get("device_id")
    needs_cookie = not device_id
    if not device_id:
        device_id = get_device_id()

    error = None

    if request.method == "POST":
        action = request.form.get("action", "request")
        name = request.form.get("name", "").strip()
        key = request.form.get("key", "").strip().upper()

        if action == "key_only":
            if not key:
                error = "Key enter karo!"
            elif key in approved_data["keys"]:
                kinfo = approved_data["keys"][key]
                if kinfo.get("used_by"):
                    error = "Ye key pehle hi use ho chuki hai!"
                else:
                    dur = kinfo.get("duration_seconds", 86400)
                    now = time.time()
                    expires_at = None if dur == 0 else now + dur
                    pname = approved_data["pending"].get(device_id, {}).get("name", "User")
                    kinfo["used_by"] = device_id
                    kinfo["used_by_name"] = pname
                    kinfo["used_at"] = now
                    approved_data["approved"][device_id] = {
                        "name": pname,
                        "approved_at": now,
                        "expires_at": expires_at,
                        "key_used": key,
                        "last_seen": now
                    }
                    if device_id in approved_data["pending"]:
                        del approved_data["pending"][device_id]
                    add_log(device_id, "KEY_ACTIVATED", f"Key {key} used by {pname}")
                    save_data()
            else:
                error = "Invalid ya expired key!"
        else:
            if not name:
                error = "Apna naam daalna zaroori hai!"
            else:
                if key:
                    if key in approved_data["keys"] and not approved_data["keys"][key].get("used_by"):
                        kinfo = approved_data["keys"][key]
                        dur = kinfo.get("duration_seconds", 86400)
                        now = time.time()
                        expires_at = None if dur == 0 else now + dur
                        kinfo["used_by"] = device_id
                        kinfo["used_by_name"] = name
                        kinfo["used_at"] = now
                        approved_data["approved"][device_id] = {
                            "name": name,
                            "approved_at": now,
                            "expires_at": expires_at,
                            "key_used": key,
                            "last_seen": now
                        }
                        if device_id in approved_data["pending"]:
                            del approved_data["pending"][device_id]
                        if device_id in approved_data["rejected"]:
                            del approved_data["rejected"][device_id]
                        add_log(device_id, "AUTO_APPROVED_BY_KEY", f"{name} used key {key}")
                        save_data()
                    else:
                        error = "Key galat hai ya expire ho chuki hai!"
                else:
                    if device_id not in approved_data["approved"]:
                        approved_data["pending"][device_id] = {
                            "name": name,
                            "key": "",
                            "requested_at": time.time()
                        }
                        if device_id in approved_data["rejected"]:
                            del approved_data["rejected"][device_id]
                        add_log(device_id, "REQUEST_SENT", f"{name} requested access")
                        save_data()

        resp = make_response(redirect(url_for("index")))
        resp.set_cookie("device_id", device_id, max_age=60*60*24*365, httponly=True, samesite="Lax")
        return resp

    status = "new"
    pending_name = ""
    approved_name = ""
    expires_at = None
    time_left_text = ""

    if device_id in approved_data["approved"]:
        info = approved_data["approved"][device_id]
        if info.get("expires_at") and time.time() >= info["expires_at"]:
            del approved_data["approved"][device_id]
            save_data()
            status = "new"
        else:
            status = "approved"
            approved_name = info.get("name", "User")
            expires_at = info.get("expires_at")
            time_left_text = remaining_time_text(expires_at)
            info["last_seen"] = time.time()
    elif device_id in approved_data["pending"]:
        status = "pending"
        pending_name = approved_data["pending"][device_id].get("name", "User")
    elif device_id in approved_data["rejected"]:
        status = "rejected"

    resp = make_response(render_template_string(
        APPROVAL_PAGE,
        device_id=device_id,
        status=status,
        error=error,
        pending_name=pending_name,
        approved_name=approved_name,
        expires_at=expires_at,
        time_left_text=time_left_text,
        announcement=approved_data.get("announcement", "")
    ))
    if needs_cookie:
        resp.set_cookie("device_id", device_id, max_age=60*60*24*365, httponly=True, samesite="Lax")
    return resp


@app.route("/dashboard")
def dashboard():
    if not is_device_approved():
        return redirect("/")
    did = request.cookies.get("device_id")
    info = approved_data["approved"][did]
    add_log(did, "DASHBOARD_VIEW", "Opened dashboard")
    return render_template_string(
        MODERN_DASHBOARD,
        user_name=info.get("name", "User"),
        expires_at=info.get("expires_at"),
        time_left_text=remaining_time_text(info.get("expires_at")),
        announcement=approved_data.get("announcement", "")
    )


@app.route("/api/log_access", methods=["POST"])
def api_log_access():
    if not is_device_approved():
        return Response("Unauthorized", 403)
    did = request.cookies.get("device_id")
    data = request.get_json(silent=True) or {}
    srv = data.get("server", "unknown")
    label = SERVER_LABELS.get(srv, srv)
    add_log(did, "SERVER_OPEN", f"Opened {label}")
    return {"ok": True}

# ================= ADMIN ROUTES =================

@app.route("/admin", methods=["GET", "POST"])
def admin_panel():
    if request.method == "POST" and "password" in request.form:
        if request.form.get("password") == ADMIN_PASSWORD:
            session["is_admin"] = True
            session.permanent = True
            return redirect(url_for("admin_panel"))
        return render_template_string(ADMIN_PANEL_HTML, logged_in=False, error="Galat password!")

    if not session.get("is_admin"):
        return render_template_string(ADMIN_PANEL_HTML, logged_in=False)

    cleanup_expired()
    now = time.time()

    online_count = 0
    approved_view = {}
    for did, info in approved_data["approved"].items():
        is_on = (now - info.get("last_seen", 0)) <= ONLINE_WINDOW_SECONDS
        if is_on:
            online_count += 1
        approved_view[did] = {
            **info,
            "is_online": is_on,
            "time_left": remaining_time_text(info.get("expires_at"))
        }

    keys_view = {}
    dur_labels = {3600:"1 Hour", 21600:"6 Hours", 86400:"1 Day", 604800:"7 Days", 2592000:"30 Days", 0:"Lifetime"}
    for k, kinfo in approved_data["keys"].items():
        keys_view[k] = {
            **kinfo,
            "duration_label": dur_labels.get(kinfo.get("duration_seconds"), f"{kinfo.get('duration_seconds')}s"),
            "time_left": remaining_time_text(kinfo.get("expires_at"))
        }

    logs_view = []
    for lg in approved_data["logs"][-150:]:
        t = time.strftime("%d-%m %H:%M:%S", time.localtime(lg["time"]))
        logs_view.append({**lg, "time_str": t})

    stats = {
        "online": online_count,
        "approved": len(approved_data["approved"]),
        "pending": len(approved_data["pending"]),
        "keys": len(approved_data["keys"])
    }

    return render_template_string(
        ADMIN_PANEL_HTML,
        logged_in=True,
        stats=stats,
        announcement=approved_data.get("announcement", ""),
        keys=keys_view,
        pending=approved_data["pending"],
        approved=approved_view,
        rejected=approved_data["rejected"],
        logs=logs_view
    )


@app.route("/admin/logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect(url_for("admin_panel"))


@app.route("/admin/approve", methods=["POST"])
@admin_required
def admin_approve():
    did = request.form.get("device_id", "").strip()
    dur = int(request.form.get("duration", 86400))
    if did:
        now = time.time()
        name = "User"
        if did in approved_data["pending"]:
            name = approved_data["pending"][did].get("name", "User")
            del approved_data["pending"][did]
        elif did in approved_data["rejected"]:
            name = approved_data["rejected"][did].get("name", "User")
            del approved_data["rejected"][did]
        expires_at = None if dur == 0 else now + dur
        approved_data["approved"][did] = {
            "name": name,
            "approved_at": now,
            "expires_at": expires_at,
            "key_used": "",
            "last_seen": now
        }
        add_log(did, "ADMIN_APPROVED", f"{name} approved for {dur}s")
        save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/reject", methods=["POST"])
@admin_required
def admin_reject():
    did = request.form.get("device_id", "").strip()
    if did:
        name = "User"
        if did in approved_data["pending"]:
            name = approved_data["pending"][did].get("name", "User")
            del approved_data["pending"][did]
        elif did in approved_data["approved"]:
            name = approved_data["approved"][did].get("name", "User")
            del approved_data["approved"][did]
        approved_data["rejected"][did] = {"name": name, "rejected_at": time.time()}
        add_log(did, "ADMIN_REJECTED", f"{name} rejected/revoked")
        save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/remove", methods=["POST"])
@admin_required
def admin_remove():
    did = request.form.get("device_id", "").strip()
    if did:
        name = approved_data["approved"].get(did, {}).get("name", "User")
        if did in approved_data["approved"]:
            del approved_data["approved"][did]
        add_log(did, "ADMIN_REMOVED", f"{name} removed from approved list")
        save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/generate_key", methods=["POST"])
@admin_required
def admin_generate_key():
    custom = request.form.get("custom_key", "").strip().upper()
    dur = int(request.form.get("duration", 86400))
    key_code = custom if custom else "PRINCE-" + ''.join(random.choices(string.ascii_uppercase + string.digits, k=6))
    approved_data["keys"][key_code] = {
        "duration_seconds": dur,
        "created_at": time.time(),
        "expires_at": None,
        "used_by": None,
        "used_by_name": None
    }
    add_log("-", "KEY_GENERATED", f"Generated key {key_code} for {dur}s")
    save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/delete_key", methods=["POST"])
@admin_required
def admin_delete_key():
    k = request.form.get("key_code", "").strip().upper()
    if k in approved_data["keys"]:
        del approved_data["keys"][k]
        add_log("-", "KEY_DELETED", f"Deleted key {k}")
        save_data()
    return redirect(url_for("admin_panel"))


@app.route("/admin/announcement", methods=["POST"])
@admin_required
def admin_announcement():
    msg = request.form.get("announcement", "").strip()
    approved_data["announcement"] = msg
    add_log("-", "ANNOUNCEMENT_UPDATED", msg[:80])
    save_data()
    return redirect(url_for("admin_panel"))

# ================= PROXY & FRAME ROUTES =================

@app.route("/Prince-Vps/<server>", defaults={"subpath": ""}, methods=["GET", "POST"], strict_slashes=False)
@app.route("/Prince-Vps/<server>/", defaults={"subpath": ""}, methods=["GET", "POST"])
@app.route("/Prince-Vps/<server>/<path:subpath>", methods=["GET", "POST"], strict_slashes=False)
def proxy(server, subpath):
    if not is_device_approved():
        return Response("<h1>403 — Unauthorized</h1><p>Device approved nahi hai ya expire ho gaya.</p>",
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
                     if k.lower() not in ("host", "connection", "accept-encoding", "content-length")},
            data=request.get_data(),
            allow_redirects=False,
            timeout=60,
        )
    except requests.RequestException as e:
        return Response(f"Backend error: {e}", status=502)

    out_headers = []
    for k, v in resp.headers.items():
        kl = k.lower()
        if kl in ("content-encoding", "content-length", "transfer-encoding", "connection"):
            continue
        if kl == "location":
            v = v.replace(backend, f"/Prince-Vps/{server}")
        if kl == "set-cookie":
            v = re.sub(r';\s*domain=[^;]+', '', v, flags=re.I)
        out_headers.append((k, v))

    content = resp.content
    ct = resp.headers.get("content-type", "").lower()
    if any(t in ct for t in ("text/html", "text/css", "javascript")):
        try:
            text = content.decode("utf-8", errors="ignore")
            text = text.replace(backend, f"/Prince-Vps/{server}")
            content = text.encode("utf-8")
        except Exception:
            pass

    return Response(content, status=resp.status_code, headers=out_headers)


@app.route("/frame/<server>", strict_slashes=False)
def frame(server):
    if not is_device_approved():
        return Response("403 — Unauthorized", status=403)
    if server not in SERVER_BACKENDS:
        return Response("Unknown server", status=404)
    return f"""
    <!DOCTYPE html><html><head><title>Loading...</title>
    <style>body{{margin:0;padding:0;background:#0a1a0f}}iframe{{width:100%;height:100vh;border:none}}</style>
    </head><body>
    <iframe src="{SERVER_BACKENDS[server]}" allow="clipboard-write; clipboard-read" referrerpolicy="no-referrer"></iframe>
    </body></html>
    """


if __name__ == '__main__':
    port = int(os.environ.get("PORT", 5000))
    print(f"🚀 Prince-Vps Panel Running on port {port}")
    app.run(host='0.0.0.0', port=port, debug=False)
