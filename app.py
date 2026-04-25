from flask import Flask, render_template, redirect, url_for, flash, request, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import json
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = 'dev-secret-key-change-in-production'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///site.db'
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'

# ---------- Database Models (could also be in models.py) ----------
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    activities = db.relationship('Activity', backref='author', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Activity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    date = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    category = db.Column(db.String(20), nullable=False)  # transport, electricity, diet
    subcategory = db.Column(db.String(30), nullable=False)  # car, bus, meat, etc.
    value = db.Column(db.Float, nullable=False)  # km, kWh, meals
    emission_kg = db.Column(db.Float, nullable=False)  # calculated CO2e

    def __repr__(self):
        return f"Activity('{self.category}', {self.emission_kg} kg)"

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ---------- Emission Factors (kg CO2e per unit) ----------
EMISSION_FACTORS = {
    'transport': {
        'car_petrol': 0.192,   # per km
        'car_diesel': 0.171,
        'bus': 0.105,
        'train': 0.041,
        'bike': 0.0,
        'walk': 0.0
    },
    'electricity': {
        'grid_avg': 0.475       # per kWh (adjustable via location)
    },
    'diet': {
        'meat_heavy': 7.2,      # per meal (avg)
        'meat_moderate': 3.8,
        'vegetarian': 1.5,
        'vegan': 0.7
    }
}

# ---------- Helper Functions ----------
def calculate_emission(category, subcat, value):
    if category == 'transport':
        return value * EMISSION_FACTORS['transport'].get(subcat, 0)
    elif category == 'electricity':
        return value * EMISSION_FACTORS['electricity']['grid_avg']
    elif category == 'diet':
        return value * EMISSION_FACTORS['diet'].get(subcat, 0)
    return 0

def get_weekly_data(user_id):
    """Return JSON for Chart.js: last 7 days emissions by category."""
    end_date = datetime.utcnow().date()
    start_date = end_date - timedelta(days=6)
    activities = Activity.query.filter(
        Activity.user_id == user_id,
        Activity.date >= start_date,
        Activity.date <= end_date + timedelta(days=1)
    ).all()

    days = [(start_date + timedelta(days=i)).strftime('%a') for i in range(7)]
    data = {cat: [0]*7 for cat in ['transport', 'electricity', 'diet']}

    for act in activities:
        day_idx = (act.date.date() - start_date).days
        if 0 <= day_idx < 7:
            data[act.category][day_idx] += act.emission_kg

    return {
        'labels': days,
        'datasets': [
            {'label': 'Transport', 'data': data['transport'], 'backgroundColor': '#f97316'},
            {'label': 'Electricity', 'data': data['electricity'], 'backgroundColor': '#3b82f6'},
            {'label': 'Diet', 'data': data['diet'], 'backgroundColor': '#10b981'}
        ]
    }

# ---------- Routes ----------
@app.route('/')
def home():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        if User.query.filter_by(username=username).first():
            flash('Username already taken', 'danger')
            return redirect(url_for('register'))
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        flash('Account created! Please log in.', 'success')
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('dashboard'))
        flash('Invalid credentials', 'danger')
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))

@app.route('/dashboard')
@login_required
def dashboard():
    # Get total footprint (last 30 days)
    month_ago = datetime.utcnow() - timedelta(days=30)
    total = db.session.query(db.func.sum(Activity.emission_kg)).filter(
        Activity.user_id == current_user.id,
        Activity.date >= month_ago
    ).scalar() or 0

    # Get breakdown by category
    breakdown = db.session.query(
        Activity.category,
        db.func.sum(Activity.emission_kg)
    ).filter(
        Activity.user_id == current_user.id,
        Activity.date >= month_ago
    ).group_by(Activity.category).all()
    breakdown_dict = dict(breakdown)

    # Generate recommendation based on highest category
    top_category = max(breakdown_dict, key=breakdown_dict.get) if breakdown_dict else None
    recommendations = {
        'transport': "Try carpooling or switching to public transport two days a week.",
        'electricity': "Switch to LED bulbs and unplug devices when not in use.",
        'diet': "Incorporate one plant‑based meal per day to reduce emissions significantly."
    }
    rec = recommendations.get(top_category, "Keep tracking to get personalized advice!")

    # Offset suggestion (USD 15 per ton CO2e)
    offset_cost = round(total * 0.015, 2)

    return render_template('dashboard.html',
                           total_kg=round(total, 1),
                           breakdown=breakdown_dict,
                           recommendation=rec,
                           offset_cost=offset_cost)

@app.route('/add_activity', methods=['GET', 'POST'])
@login_required
def add_activity():
    if request.method == 'POST':
        category = request.form.get('category')
        subcat = request.form.get('subcategory')
        value = float(request.form.get('value'))
        emission = calculate_emission(category, subcat, value)

        activity = Activity(
            user_id=current_user.id,
            category=category,
            subcategory=subcat,
            value=value,
            emission_kg=emission
        )
        db.session.add(activity)
        db.session.commit()
        flash(f'Logged {emission:.2f} kg CO₂e', 'success')
        return redirect(url_for('dashboard'))
    return render_template('add_activity.html')

@app.route('/api/chart_data')
@login_required
def chart_data():
    return jsonify(get_weekly_data(current_user.id))

@app.route('/api/offset_projects')
def offset_projects():
    """Mock API returning verified offset projects."""
    projects = [
        {"name": "Amazon Rainforest Conservation", "location": "Brazil", "price_per_ton": 12.5},
        {"name": "Wind Power Expansion, India", "location": "India", "price_per_ton": 9.8},
        {"name": "Clean Cookstoves, Kenya", "location": "Kenya", "price_per_ton": 14.2}
    ]
    return jsonify(projects)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)