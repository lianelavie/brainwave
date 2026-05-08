from flask import Flask, request, jsonify, send_file, session, redirect, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from pymongo import MongoClient
from bson import ObjectId
from datetime import datetime, timedelta
import os
import certifi
from dotenv import load_dotenv
load_dotenv()
from utils import extract_text_from_pdf, summarize_text, generate_mcqs

app = Flask(__name__, static_folder='static')
app.secret_key = os.environ.get('SECRET_KEY', 'brainwave-secret-key-2024')
CORS(app, supports_credentials=True)

# ── MongoDB ────────────────────────────────────────────────────
MONGO_URI = os.environ.get('MONGO_URI', 'mongodb://localhost:27017/')
if 'mongodb+srv' in MONGO_URI:
    client = MongoClient(MONGO_URI, tlsCAFile=certifi.where())
else:
    client = MongoClient(MONGO_URI)

db            = client['study_tool']
summaries_col = db['summaries']
mcqs_col      = db['mcqs']
users_col     = db['users']
scores_col    = db['scores']
# ───────────────────────────────────────────────────────────────

UPLOAD_FOLDER = 'uploads'
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024


def doc_to_dict(doc):
    doc['_id'] = str(doc['_id'])
    return doc

def current_user():
    return session.get('user_id')

def require_auth():
    if not current_user():
        return jsonify({'error': 'Not authenticated', 'redirect': '/login.html'}), 401
    return None


# ── Serve pages ────────────────────────────────────────────────
@app.route('/')
def index():
    if not current_user():
        return redirect('/login.html')
    return send_file('index.html')

@app.route('/login.html')
def login_page():
    return send_file('login.html')

@app.route('/register.html')
def register_page():
    return send_file('register.html')

@app.route('/results.html')
def results_page():
    if not current_user():
        return redirect('/login.html')
    return send_file('results.html')

@app.route('/dashboard.html')
def dashboard_page():
    if not current_user():
        return redirect('/login.html')
    return send_file('dashboard.html')

@app.route('/summarize.html')
def summarize_page():
    if not current_user():
        return redirect('/login.html')
    return send_file('summarize.html')

@app.route('/mcq.html')
def mcq_page():
    if not current_user():
        return redirect('/login.html')
    return send_file('mcq.html')

@app.route('/favicon.ico')
def favicon():
    return send_from_directory('static', 'favicon.ico', mimetype='image/x-icon')


# ── Auth routes ────────────────────────────────────────────────
@app.route('/auth/register', methods=['POST'])
def register():
    data     = request.get_json()
    name     = data.get('name', '').strip()
    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not name or not email or not password:
        return jsonify({'error': 'All fields are required'}), 400
    if len(password) < 6:
        return jsonify({'error': 'Password must be at least 6 characters'}), 400
    if users_col.find_one({'email': email}):
        return jsonify({'error': 'Email already registered'}), 409

    user = {
        'name':       name,
        'email':      email,
        'password':   generate_password_hash(password),
        'created_at': datetime.utcnow()
    }
    result = users_col.insert_one(user)
    session['user_id']    = str(result.inserted_id)
    session['user_name']  = name
    session['user_email'] = email
    return jsonify({'message': 'Registered successfully', 'name': name})


@app.route('/auth/login', methods=['POST'])
def login():
    data     = request.get_json()
    email    = data.get('email', '').strip().lower()
    password = data.get('password', '')

    user = users_col.find_one({'email': email})
    if not user or not check_password_hash(user['password'], password):
        return jsonify({'error': 'Invalid email or password'}), 401

    session['user_id']    = str(user['_id'])
    session['user_name']  = user['name']
    session['user_email'] = email
    return jsonify({'message': 'Login successful', 'name': user['name']})


@app.route('/auth/logout', methods=['POST'])
def logout():
    session.clear()
    return jsonify({'message': 'Logged out'})


@app.route('/auth/me', methods=['GET'])
def me():
    uid = current_user()
    if not uid:
        return jsonify({'error': 'Not authenticated'}), 401
    return jsonify({
        'id':    uid,
        'name':  session.get('user_name'),
        'email': session.get('user_email')
    })


# ── Summarize ──────────────────────────────────────────────────
@app.route('/summarize', methods=['POST'])
def summarize():
    auth_err = require_auth()
    if auth_err: return auth_err

    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400

    file = request.files['file']
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'File must be a PDF'}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)

    try:
        text = extract_text_from_pdf(filepath)
        if not text:
            return jsonify({'error': 'Could not extract text from PDF'}), 400

        summary = summarize_text(text)
        os.remove(filepath)

        record = {
            'user_id':    current_user(),
            'filename':   filename,
            'summary':    summary,
            'created_at': datetime.utcnow()
        }
        result = summaries_col.insert_one(record)
        record['_id'] = str(result.inserted_id)
        return jsonify({'summary': summary, 'id': record['_id']})

    except Exception as e:
        if os.path.exists(filepath): os.remove(filepath)
        return jsonify({'error': str(e)}), 500


# ── Generate MCQs ──────────────────────────────────────────────
@app.route('/generate-mcq', methods=['POST'])
def generate_mcq():
    auth_err = require_auth()
    if auth_err: return auth_err

    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400

    file = request.files['file']
    if not file.filename.lower().endswith('.pdf'):
        return jsonify({'error': 'File must be a PDF'}), 400

    filename = secure_filename(file.filename)
    filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(filepath)

    try:
        text = extract_text_from_pdf(filepath)
        if not text:
            return jsonify({'error': 'Could not extract text from PDF'}), 400

        mcqs = generate_mcqs(text)
        os.remove(filepath)

        record = {
            'user_id':    current_user(),
            'filename':   filename,
            'mcqs':       mcqs,
            'created_at': datetime.utcnow()
        }
        result = mcqs_col.insert_one(record)
        record['_id'] = str(result.inserted_id)
        return jsonify({'mcqs': mcqs, 'id': record['_id']})

    except Exception as e:
        if os.path.exists(filepath): os.remove(filepath)
        return jsonify({'error': str(e)}), 500


# ── Save MCQ score ─────────────────────────────────────────────
@app.route('/scores', methods=['POST'])
def save_score():
    auth_err = require_auth()
    if auth_err: return auth_err

    data   = request.get_json()
    record = {
        'user_id':    current_user(),
        'mcq_id':     data.get('mcq_id'),
        'filename':   data.get('filename'),
        'score':      data.get('score'),
        'total':      data.get('total'),
        'percent':    round((data.get('score', 0) / max(data.get('total', 1), 1)) * 100, 1),
        'created_at': datetime.utcnow()
    }
    scores_col.insert_one(record)
    return jsonify({'message': 'Score saved'})


# ── History ────────────────────────────────────────────────────
@app.route('/history/summaries', methods=['GET'])
def get_summary_history():
    auth_err = require_auth()
    if auth_err: return auth_err
    docs = list(summaries_col.find({'user_id': current_user()}).sort('created_at', -1))
    return jsonify([doc_to_dict(d) for d in docs])


@app.route('/history/mcqs', methods=['GET'])
def get_mcq_history():
    auth_err = require_auth()
    if auth_err: return auth_err
    docs = list(mcqs_col.find({'user_id': current_user()}).sort('created_at', -1))
    return jsonify([doc_to_dict(d) for d in docs])


@app.route('/history/summaries/<id>', methods=['GET'])
def get_summary_by_id(id):
    auth_err = require_auth()
    if auth_err: return auth_err
    try:
        doc = summaries_col.find_one({'_id': ObjectId(id), 'user_id': current_user()})
        if not doc: return jsonify({'error': 'Not found'}), 404
        return jsonify(doc_to_dict(doc))
    except Exception:
        return jsonify({'error': 'Invalid ID'}), 400


@app.route('/history/mcqs/<id>', methods=['GET'])
def get_mcq_by_id(id):
    auth_err = require_auth()
    if auth_err: return auth_err
    try:
        doc = mcqs_col.find_one({'_id': ObjectId(id), 'user_id': current_user()})
        if not doc: return jsonify({'error': 'Not found'}), 404
        return jsonify(doc_to_dict(doc))
    except Exception:
        return jsonify({'error': 'Invalid ID'}), 400


@app.route('/history/summaries/<id>', methods=['DELETE'])
def delete_summary(id):
    auth_err = require_auth()
    if auth_err: return auth_err
    try:
        res = summaries_col.delete_one({'_id': ObjectId(id), 'user_id': current_user()})
        if res.deleted_count == 0: return jsonify({'error': 'Not found'}), 404
        return jsonify({'message': 'Deleted'})
    except Exception:
        return jsonify({'error': 'Invalid ID'}), 400


@app.route('/history/mcqs/<id>', methods=['DELETE'])
def delete_mcq(id):
    auth_err = require_auth()
    if auth_err: return auth_err
    try:
        res = mcqs_col.delete_one({'_id': ObjectId(id), 'user_id': current_user()})
        if res.deleted_count == 0: return jsonify({'error': 'Not found'}), 404
        return jsonify({'message': 'Deleted'})
    except Exception:
        return jsonify({'error': 'Invalid ID'}), 400


# ── Analytics ──────────────────────────────────────────────────
@app.route('/analytics', methods=['GET'])
def analytics():
    auth_err = require_auth()
    if auth_err: return auth_err

    uid = current_user()

    total_summaries = summaries_col.count_documents({'user_id': uid})
    total_mcq_sets  = mcqs_col.count_documents({'user_id': uid})
    all_scores      = list(scores_col.find({'user_id': uid}).sort('created_at', 1))

    avg_score = 0
    if all_scores:
        avg_score = round(sum(s['percent'] for s in all_scores) / len(all_scores), 1)

    score_trend = [
        {
            'filename': s['filename'],
            'percent':  s['percent'],
            'score':    s['score'],
            'total':    s['total'],
            'date':     s['created_at'].strftime('%d %b')
        }
        for s in all_scores[-10:]
    ]

    best  = max(all_scores, key=lambda x: x['percent']) if all_scores else None
    worst = min(all_scores, key=lambda x: x['percent']) if all_scores else None

    today    = datetime.utcnow().date()
    activity = []
    for i in range(6, -1, -1):
        day       = today - timedelta(days=i)
        day_start = datetime(day.year, day.month, day.day)
        day_end   = datetime(day.year, day.month, day.day, 23, 59, 59)
        count = (
            summaries_col.count_documents({'user_id': uid, 'created_at': {'$gte': day_start, '$lte': day_end}}) +
            mcqs_col.count_documents({'user_id': uid, 'created_at': {'$gte': day_start, '$lte': day_end}})
        )
        activity.append({'day': day.strftime('%a'), 'count': count})

    return jsonify({
        'total_summaries': total_summaries,
        'total_mcq_sets':  total_mcq_sets,
        'total_attempts':  len(all_scores),
        'avg_score':       avg_score,
        'score_trend':     score_trend,
        'best':  {'filename': best['filename'],  'percent': best['percent']}  if best  else None,
        'worst': {'filename': worst['filename'], 'percent': worst['percent']} if worst else None,
        'activity': activity,
        'name': session.get('user_name')
    })


if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)