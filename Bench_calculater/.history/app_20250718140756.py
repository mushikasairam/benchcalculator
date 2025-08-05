from flask import Flask, request, jsonify, render_template, session, redirect, url_for
from flask_cors import CORS
from pymongo import MongoClient
from datetime import datetime, timedelta
import pandas as pd
from bson import ObjectId
from dateutil import parser
import os
import random
import string
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from functools import wraps
import re
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)

# Secret key for session management
app.secret_key = 'your-secret-key-change-this-in-production'

# Email configuration (configure these with your email settings)
EMAIL_HOST = 'smtp.outlook.com'
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_USERNAME = 'pbs@prowesssoft.com'
EMAIL_PASSWORD = 'thffnrhmbjnjlsjd'
EMAIL_FROM = 'pbs@prowesssoft.com'

# MongoDB connection
client = MongoClient('mongodb://localhost:27017/')
db = client['bench_calculator']
resources_collection = db['resources']
forecasts_collection = db['forecasts']
otp_collection = db['otp_sessions']
users_collection = db['users']

# --- Authentication Functions ---
def generate_otp():
    """Generate a 6-digit OTP"""
    return ''.join(random.choices(string.digits, k=6))

def validate_email(email):
    """Validate email format"""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def send_email_otp(email, otp):
    """
    Send OTP to email address
    Configure your email settings above
    """
    try:
        # Create message
        msg = MIMEMultipart()
        msg['From'] = EMAIL_FROM
        msg['To'] = email
        msg['Subject'] = 'Login OTP - Bench Calculator'
        
        # Email body
        body = f"""
        Hello,
        
        Your login OTP for Bench Calculator is: {otp}
        
        This OTP will expire in 5 minutes.
        
        If you didn't request this OTP, please ignore this email.
        
        Best regards,
        Bench Calculator Team
        """
        
        msg.attach(MIMEText(body, 'plain'))
        
        # Create SMTP session
        server = smtplib.SMTP(EMAIL_HOST, EMAIL_PORT)
        server.starttls()
        server.login(EMAIL_USERNAME, EMAIL_PASSWORD)
        
        # Send email
        text = msg.as_string()
        server.sendmail(EMAIL_FROM, email, text)
        server.quit()
        
        print(f"OTP sent to {email}: {otp}")
        return True
        
    except Exception as e:
        print(f"Failed to send email: {str(e)}")
        return False

def login_required(f):
    """Decorator to require login for protected routes"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'authenticated' not in session or not session['authenticated']:
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        return f(*args, **kwargs)
    return decorated_function

# --- Authentication Routes ---
@app.route('/login')
def login_page():
    """Render login page"""
    return render_template('login.html')


@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.json
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    if not email or not password:
        return jsonify({'success': False, 'error': 'Email and password are required.'}), 400
    user = users_collection.find_one({'email': email})
    if not user or not check_password_hash(user['password'], password):
        return jsonify({'success': False, 'error': 'Invalid email or password.'}), 401
    session['authenticated'] = True
    session['email'] = email
    session['login_time'] = datetime.now().isoformat()
    # Check for first login
    if user.get('is_first_login', True):
        return jsonify({'success': True, 'first_login': True})
    return jsonify({'success': True, 'message': 'Login successful.'})
  
@app.route('/api/send-otp', methods=['POST'])
def send_otp_route():
    """Send OTP to user's email address"""
    try:
        data = request.json
        email = data.get('email', '').strip()
        
        if not email:
            return jsonify({'success': False, 'error': 'Email address is required'}), 400
        
        # Validate email format
        if not validate_email(email):
            return jsonify({'success': False, 'error': 'Invalid email address format'}), 400
        
        # Generate OTP
        otp = generate_otp()
        
        # Store OTP in database with expiration
        otp_data = {
            'email': email,
            'otp': otp,
            'created_at': datetime.now(),
            'expires_at': datetime.now() + timedelta(minutes=5),  # OTP expires in 5 minutes
            'verified': False
        }
        
        # Remove any existing OTP for this email
        otp_collection.delete_many({'email': email})
        
        # Insert new OTP
        otp_collection.insert_one(otp_data)
        
        # Send OTP via email
        if send_email_otp(email, otp):
            return jsonify({'success': True, 'message': 'OTP sent successfully to your email'})
        else:
            return jsonify({'success': False, 'error': 'Failed to send OTP email'}), 500
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/verify-otp', methods=['POST'])
def verify_otp_route():
    """Verify OTP and create session"""
    try:
        data = request.json
        email = data.get('email', '').strip()
        otp = data.get('otp', '').strip()
        
        if not email or not otp:
            return jsonify({'success': False, 'error': 'Email address and OTP are required'}), 400
        
        # Find OTP record
        otp_record = otp_collection.find_one({
            'email': email,
            'otp': otp,
            'verified': False,
            'expires_at': {'$gt': datetime.now()}
        })
        
        if not otp_record:
            return jsonify({'success': False, 'error': 'Invalid or expired OTP'}), 400
        
        # Mark OTP as verified
        otp_collection.update_one(
            {'_id': otp_record['_id']},
            {'$set': {'verified': True}}
        )
        
        # Create session
        session['authenticated'] = True
        session['email'] = email
        session['login_time'] = datetime.now().isoformat()
        
        return jsonify({'success': True, 'message': 'OTP verified successfully'})
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/logout', methods=['POST'])
def logout():
    """Logout user and clear session"""
    session.clear()
    return jsonify({'success': True, 'message': 'Logged out successfully'})

@app.route('/api/check-auth', methods=['GET'])
def check_auth():
    """Check if user is authenticated"""
    if 'authenticated' in session and session['authenticated']:
        return jsonify({'success': True, 'authenticated': True, 'email': session.get('email')})
    else:
        return jsonify({'success': True, 'authenticated': False})

@app.route('/api/reset-password', methods=['POST'])
def reset_password():
    data = request.json
    email = data.get('email', '').strip().lower()
    otp = data.get('otp', '').strip()
    new_password = data.get('new_password', '')
    if not email or not otp or not new_password:
        return jsonify({'success': False, 'error': 'Email, OTP, and new password are required.'}), 400
    # Find OTP record
    otp_record = otp_collection.find_one({
        'email': email,
        'otp': otp,
        'verified': False,
        'expires_at': {'$gt': datetime.now()}
    })
    if not otp_record:
        return jsonify({'success': False, 'error': 'Invalid or expired OTP.'}), 400
    # Update user password
    user = users_collection.find_one({'email': email})
    if not user:
        return jsonify({'success': False, 'error': 'User not found.'}), 404
    hashed_password = generate_password_hash(new_password)
    users_collection.update_one({'email': email}, {'$set': {'password': hashed_password}})
    # Mark OTP as verified/used
    otp_collection.update_one({'_id': otp_record['_id']}, {'$set': {'verified': True}})
    return jsonify({'success': True, 'message': 'Password reset successful.'})

                  


# --- Helper Functions ---
def serialize_doc(doc):
    if doc:
        doc['_id'] = str(doc['_id'])
    return doc

def parse_date(date_str):
    if pd.isna(date_str) or date_str == '':
        return None
    try:
        if isinstance(date_str, str):
            dt = parser.parse(date_str)
            return dt.replace(hour=0, minute=0, second=0, microsecond=0)
        return date_str
    except:
        return None

def safe_str(value, default=''):
    if pd.isna(value):
        return default
    return str(value)

def safe_float(value, default=0):
    if pd.isna(value) or value == '' or value == '-':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default

# --- Main Routes (Protected) ---
@app.route('/')
def index():
    """Main application page - requires authentication"""
    if 'authenticated' not in session or not session['authenticated']:
        return redirect(url_for('login_page'))
    return render_template('index.html')


@app.route('/api/upload-resources', methods=['POST'])

def upload_resources():
    try:
        file = request.files['file']
        if not (file.filename.endswith('.xlsx') or file.filename.endswith('.xls')):
            return jsonify({'success': False, 'error': 'Invalid file format.'}), 400
            
        df = pd.read_excel(file)
        resources_collection.delete_many({})
        forecasts_collection.delete_many({}) # Also clear old forecasts
        resources = []
        for _, row in df.iterrows():
            end_date = parse_date(row.get('End Date', ''))
            is_bench = (
                row.get('EmpBillability') == 'Bench' or
                pd.isna(row.get('End Date')) or
                row.get('Allocation Status') != 'Active' or
                (end_date and end_date < datetime.now())
            )
            resource = {
                'emp_id': safe_str(row.get('EMP ID')),
                'associate_name': safe_str(row.get('Associate Name')),
                'hire_date': safe_str(row.get('Hire Date')),
                'exp_at_hire': safe_float(row.get('Exp at Hire')),
                'relevant_exp': safe_float(row.get('Relevant Exp')),
                'prowess_tenure': safe_float(row.get('Prowess Tenure')),
                'total_exp': safe_float(row.get('Total Exp')),
                'resource_manager': safe_str(row.get('Resource Manager')),
                'employment_type': safe_str(row.get('Employment Type')),
                'department': safe_str(row.get('Department')),
                'practice': safe_str(row.get('Practice')),
                'technology': safe_str(row.get('Technology')),
                'sub_project': safe_str(row.get('Sub Project')),
                'emp_billability': safe_str(row.get('EmpBillability')),
                'start_date': safe_str(row.get('Start Date')),
                'end_date': safe_str(row.get('End Date')),
                'allocation_fte': safe_float(row.get('Allocation FTE'), 1),
                'billable_fte': safe_float(row.get('Billable FTE'), 1),
                'ctc': safe_float(row.get('CTC')),
                'allocated_project_cost': safe_float(row.get('Allocated Project Cost')),
                'allocation_status': safe_str(row.get('Allocation Status', 'Bench')),
                'revenue': safe_float(row.get('Revenue')),
                'probability_indicator': safe_float(row.get('Probability Indicator')),
                'billability_weightage': safe_str(row.get('Billability Weightage', '1.0')),
                'project_manager': safe_str(row.get('Project Manager')),
                'project_type': safe_str(row.get('Project Type')),
                'base_location': safe_str(row.get('Base Location')),
                'designation': safe_str(row.get('Designation')),
                'category': safe_str(row.get('Category')),
                'exp_range': safe_str(row.get('Exp Range')),
                'band': safe_str(row.get('Band')),
                'is_bench': is_bench,
                'monthly_cost': safe_float(row.get('CTC')),
                'forecast_allocated': False,
                'created_at': datetime.now()
            }
            resources.append(resource)
        
        if resources:
            resources_collection.insert_many(resources)
        
        return jsonify({'success': True, 'message': f'{len(resources)} resources uploaded successfully', 'count': len(resources)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/resources', methods=['GET'])
@login_required
def get_resources():
    try:
        resources_cursor = resources_collection.find()
        serialized_resources = [serialize_doc(doc) for doc in resources_cursor]
        return jsonify({'success': True, 'resources': serialized_resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# --- Forecast CRUD Operations (Protected) ---
@app.route('/api/forecast', methods=['POST'])
@login_required
def add_forecast():
    try:
        data = request.json
        resource_allocations = data.get('resource_allocations', [])
        
        if not resource_allocations:
            return jsonify({'success': False, 'error': 'At least one resource allocation is required.'}), 400

        employee_ids = [alloc['emp_id'] for alloc in resource_allocations]
        resources = list(resources_collection.find({'emp_id': {'$in': employee_ids}}))
        monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        total_monthly_revenue = sum(alloc.get('monthly_revenue', 0) for alloc in resource_allocations)
        
        # Calculate total project revenue
        total_project_revenue = 0
        for alloc in resource_allocations:
            if alloc.get('start_date') and alloc.get('end_date'):
                start = datetime.fromisoformat(alloc['start_date'])
                end = datetime.fromisoformat(alloc['end_date'])
                months_diff = (end.year - start.year) * 12 + (end.month - start.month) + 1
                total_project_revenue += alloc.get('monthly_revenue', 0) * months_diff

        forecast = {
            'project_name': data.get('project_name', ''),
            'client_name': data.get('client_name', ''),
            'resource_allocations': resource_allocations,
            'monthly_revenue': total_monthly_revenue,
            'total_project_revenue': total_project_revenue,
            'monthly_cost': monthly_cost,
            'created_at': datetime.now()
        }
        
        # Update resources to mark them as allocated and forecast_allocated
        resources_collection.update_many(
            {'emp_id': {'$in': employee_ids}}, 
            {'$set': {'is_bench': False, 'forecast_allocated': True}}
        )
        result = forecasts_collection.insert_one(forecast)
        forecast['_id'] = str(result.inserted_id)
        return jsonify({'success': True, 'forecast': forecast})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast/<forecast_id>', methods=['PUT'])
@login_required
def update_forecast(forecast_id):
    try:
        data = request.json
        resource_allocations = data.get('resource_allocations', [])

        if not resource_allocations:
            return jsonify({'success': False, 'error': 'At least one resource allocation is required.'}), 400

        total_monthly_revenue = sum(alloc.get('monthly_revenue', 0) for alloc in resource_allocations)
        employee_ids = [alloc['emp_id'] for alloc in resource_allocations]
        resources = list(resources_collection.find({'emp_id': {'$in': employee_ids}}))
        monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        
        # Calculate total project revenue
        total_project_revenue = 0
        for alloc in resource_allocations:
            if alloc.get('start_date') and alloc.get('end_date'):
                start = datetime.fromisoformat(alloc['start_date'])
                end = datetime.fromisoformat(alloc['end_date'])
                months_diff = (end.year - start.year) * 12 + (end.month - start.month) + 1
                total_project_revenue += alloc.get('monthly_revenue', 0) * months_diff
        
        update_data = {
            'project_name': data.get('project_name', ''),
            'client_name': data.get('client_name', ''),
            'resource_allocations': resource_allocations,
            'monthly_revenue': total_monthly_revenue,
            'total_project_revenue': total_project_revenue,
            'monthly_cost': monthly_cost,
        }
        
        result = forecasts_collection.update_one({'_id': ObjectId(forecast_id)}, {'$set': update_data})
        if result.matched_count == 0:
            return jsonify({'success': False, 'error': 'Forecast not found'}), 404
        
        updated_forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        return jsonify({'success': True, 'forecast': serialize_doc(updated_forecast)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
        
@app.route('/api/forecasts', methods=['GET'])
@login_required
def get_forecasts():
    try:
        forecasts_cursor = forecasts_collection.find().sort('created_at', -1)
        serialized_forecasts = [serialize_doc(doc) for doc in forecasts_cursor]
        return jsonify({'success': True, 'forecasts': serialized_forecasts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast/<forecast_id>', methods=['DELETE'])
@login_required
def delete_forecast(forecast_id):
    try:
        forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        if forecast:
            employee_ids = [alloc['emp_id'] for alloc in forecast.get('resource_allocations', [])]
            # Reset resources to bench and remove forecast_allocated flag
            resources_collection.update_many(
                {'emp_id': {'$in': employee_ids}}, 
                {'$set': {'is_bench': True, 'forecast_allocated': False}}
            )
            forecasts_collection.delete_one({'_id': ObjectId(forecast_id)})
            return jsonify({'success': True, 'message': 'Forecast deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Forecast not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# --- Metrics Calculation (Protected) ---
@app.route('/api/calculate-metrics', methods=['GET'])
@login_required
def calculate_metrics():
    try:
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        total_resources = len(resources)
        total_monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        
        # Calculate total forecast revenue from all forecasts
        total_forecast_revenue = 0
        allocated_in_forecast_ids = set()
        
        for forecast in forecasts:
            # Add the monthly revenue from the forecast
            total_forecast_revenue += forecast.get('monthly_revenue', 0)
            # Track all allocated resources
            for allocation in forecast.get('resource_allocations', []):
                allocated_in_forecast_ids.add(allocation.get('emp_id'))
        
        # Calculate existing project revenue (from resources not in forecasts)
        existing_project_revenue = 0
        for r in resources:
            if not r.get('is_bench') and r.get('emp_id') not in allocated_in_forecast_ids:
                existing_project_revenue += r.get('revenue', 0)
        
        # Total revenue includes all forecast revenue + existing projects
        total_revenue = total_forecast_revenue + existing_project_revenue
        profit_loss = total_revenue - total_monthly_cost
        
        # Count allocated resources (all resources in any forecast)
        allocated_count = len(allocated_in_forecast_ids)
        bench_count = total_resources - allocated_count
        utilization = (allocated_count / total_resources * 100) if total_resources > 0 else 0

        metrics = {
            'total_resources': total_resources,
            'allocated_resources': allocated_count,
            'bench_count': bench_count,
            'utilization': round(utilization, 2),
            'total_revenue': round(total_revenue, 2),
            'total_monthly_cost': round(total_monthly_cost, 2),
            'profit_loss': round(profit_loss, 2),
            'status': 'Profit' if profit_loss >= 0 else 'Loss',
        }
        return jsonify({'success': True, 'metrics': metrics})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/monthly-metrics', methods=['GET'])
@login_required
def get_monthly_metrics():
    try:
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        total_monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        
        # Generate data for next 12 months
        monthly_data = []
        current_date = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        
        for i in range(12):
            month_date = current_date + timedelta(days=i*30)  # Approximate
            month_start = month_date.replace(day=1)
            # Get last day of month
            if month_start.month == 12:
                month_end = month_start.replace(year=month_start.year+1, month=1, day=1) - timedelta(days=1)
            else:
                month_end = month_start.replace(month=month_start.month+1, day=1) - timedelta(days=1)
            
            # Calculate revenue for this month
            month_revenue = 0
            for forecast in forecasts:
                for allocation in forecast.get('resource_allocations', []):
                    start_date = parse_date(allocation.get('start_date'))
                    end_date = parse_date(allocation.get('end_date'))
                    
                    if start_date and end_date:
                        # Check if allocation is active in this month
                        if start_date <= month_end and end_date >= month_start:
                            month_revenue += allocation.get('monthly_revenue', 0)
            
            # Add existing project revenue if any
            existing_revenue = 0
            allocated_ids = set()
            for forecast in forecasts:
                for alloc in forecast.get('resource_allocations', []):
                    allocated_ids.add(alloc.get('emp_id'))
            
            for r in resources:
                if not r.get('is_bench') and r.get('emp_id') not in allocated_ids:
                    # Check if resource's project is active in this month
                    resource_end_date = parse_date(r.get('end_date'))
                    if not resource_end_date or resource_end_date >= month_start:
                        existing_revenue += r.get('revenue', 0)
            
            monthly_data.append({
                'month': month_start.strftime('%b %Y'),
                'revenue': round(month_revenue + existing_revenue, 2),
                'cost': round(total_monthly_cost, 2),
                'profit_loss': round((month_revenue + existing_revenue) - total_monthly_cost, 2)
            })
        
        return jsonify({'success': True, 'monthly_data': monthly_data})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# Clean up expired OTPs (run periodically)
@app.route('/api/cleanup-otps', methods=['POST'])
def cleanup_expired_otps():
    try:
        result = otp_collection.delete_many({'expires_at': {'$lt': datetime.now()}})
        return jsonify({'success': True, 'deleted_count': result.deleted_count})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/forgot-password')
def forgot_password_page():
    return render_template('forgot-password.html')


@app.route('/register')
def register_page():
    """Render registration page"""
    return render_template('register.html')

@app.route('/api/register', methods=['POST'])
def api_register():
    data = request.json
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    if not email or not password:
        return jsonify({'success': False, 'error': 'Email and password are required.'}), 400
    if users_collection.find_one({'email': email}):
        return jsonify({'success': False, 'error': 'Email already registered.'}), 400
    hashed_password = generate_password_hash(password)
    users_collection.insert_one({
        'email': email,
        'password': hashed_password,
        'created_at': datetime.now()
    })
    return jsonify({'success': True, 'message': 'Registration successful.'})


@app.route('/first-reset-password')
def first_reset_password_page():
    return render_template('first-reset-password.html')

if __name__ == '__main__':
    if not os.path.exists('templates'):
        os.makedirs('templates')
    
    # Create login template if it doesn't exist
    if not os.path.exists('templates/login.html'):
        with open('templates/login.html', 'w') as f:
            f.write('''<!DOCTYPE html>
<html>
<head>
    <title>Login - Bench Calculator</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5; }
        .container { max-width: 400px; margin: 100px auto; background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
        h1 { text-align: center; color: #333; margin-bottom: 30px; }
        .form-group { margin-bottom: 20px; }
        label { display: block; margin-bottom: 5px; font-weight: bold; color: #555; }
        input { width: 100%; padding: 12px; border: 1px solid #ddd; border-radius: 5px; font-size: 16px; box-sizing: border-box; }
        button { width: 100%; padding: 12px; background: #007bff; color: white; border: none; border-radius: 5px; font-size: 16px; cursor: pointer; }
        button:hover { background: #0056b3; }
        button:disabled { background: #ccc; cursor: not-allowed; }
        .error { color: #dc3545; margin-top: 10px; }
        .success { color: #28a745; margin-top: 10px; }
        .otp-section { display: none; }
        .back-link { text-align: center; margin-top: 15px; }
        .back-link a { color: #007bff; text-decoration: none; font-size: 14px; }
        .back-link a:hover { text-decoration: underline; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Login</h1>
        <div id="email-section">
            <div class="form-group">
                <label for="email">Email Address:</label>
                <input type="email" id="email" placeholder="Enter your email address" required>
            </div>
            <button onclick="sendOTP()">Send OTP</button>
            <div id="email-message"></div>
        </div>
        
        <div id="otp-section" class="otp-section">
            <div class="form-group">
                <label for="otp">Enter OTP:</label>
                <input type="text" id="otp" placeholder="Enter 6-digit OTP" maxlength="6" required>
            </div>
            <button onclick="verifyOTP()">Verify OTP</button>
            <div class="back-link">
                <a href="#" onclick="goBack()">← Back to email</a>
            </div>
            <div id="otp-message"></div>
        </div>
    </div>

    <script>
        let userEmail = '';
        
        function sendOTP() {
            const email = document.getElementById('email').value.trim();
            const messageDiv = document.getElementById('email-message');
            
            if (!email) {
                messageDiv.innerHTML = '<div class="error">Please enter email address</div>';
                return;
            }
            
            // Basic email validation
            const emailRegex = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/;
            if (!emailRegex.test(email)) {
                messageDiv.innerHTML = '<div class="error">Please enter a valid email address</div>';
                return;
            }
            
            // Show loading
            messageDiv.innerHTML = '<div style="color: #6c757d;">Sending OTP...</div>';
            
            fetch('/api/send-otp', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({email: email})
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    userEmail = email;
                    messageDiv.innerHTML = '<div class="success">' + data.message + '</div>';
                    setTimeout(() => {
                        document.getElementById('email-section').style.display = 'none';
                        document.getElementById('otp-section').style.display = 'block';
                        document.getElementById('otp').focus();
                    }, 1000);
                } else {
                    messageDiv.innerHTML = '<div class="error">' + data.error + '</div>';
                }
            })
            .catch(error => {
                messageDiv.innerHTML = '<div class="error">Network error. Please try again.</div>';
            });
        }
        
        function verifyOTP() {
            const otp = document.getElementById('otp').value.trim();
            const messageDiv = document.getElementById('otp-message');
            
            if (!otp) {
                messageDiv.innerHTML = '<div class="error">Please enter OTP</div>';
                return;
            }
            
            if (otp.length !== 6) {
                messageDiv.innerHTML = '<div class="error">OTP must be 6 digits</div>';
                return;
            }
            
            // Show loading
            messageDiv.innerHTML = '<div style="color: #6c757d;">Verifying OTP...</div>';
            
            fetch('/api/verify-otp', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({email: userEmail, otp: otp})
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    messageDiv.innerHTML = '<div class="success">' + data.message + '</div>';
                    setTimeout(() => {
                        window.location.href = '/';
                    }, 1000);
                } else {
                    messageDiv.innerHTML = '<div class="error">' + data.error + '</div>';
                }
            })
            .catch(error => {
                messageDiv.innerHTML = '<div class="error">Network error. Please try again.</div>';
            });
        }
        
        function goBack() {
            document.getElementById('otp-section').style.display = 'none';
            document.getElementById('email-section').style.display = 'block';
            document.getElementById('email-message').innerHTML = '';
            document.getElementById('otp').value = '';
        }
        
        // Allow Enter key to submit
        document.getElementById('email').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') sendOTP();
        });
        
        document.getElementById('otp').addEventListener('keypress', function(e) {
            if (e.key === 'Enter') verifyOTP();
        });
    </script>
</body>
</html>''')
    
    if not os.path.exists('templates/register.html'):
        with open('templates/register.html', 'w') as f:
            f.write('''<!DOCTYPE html>
<html>
<head>
    <title>Register - Bench Calculator</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        body { font-family: Arial, sans-serif; margin: 0; padding: 20px; background-color: #f5f5f5; }
        .container { max-width: 400px; margin: 100px auto; background: white; padding: 30px; border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.1); }
        h1 { text-align: center; color: #333; margin-bottom: 30px; }
        .form-group { margin-bottom: 20px; }
        label { display: block; margin-bottom: 5px; font-weight: bold; color: #555; }
        input { width: 100%; padding: 12px; border: 1px solid #ddd; border-radius: 5px; font-size: 16px; box-sizing: border-box; }
        button { width: 100%; padding: 12px; background: #007bff; color: white; border: none; border-radius: 5px; font-size: 16px; cursor: pointer; }
        button:hover { background: #0056b3; }
        button:disabled { background: #ccc; cursor: not-allowed; }
        .error { color: #dc3545; margin-top: 10px; }
        .success { color: #28a745; margin-top: 10px; }
    </style>
</head>
<body>
    <div class="container">
        <h1>Register</h1>
        <form id="registerForm">
            <div class="form-group">
                <label for="registerEmail">Email Address:</label>
                <input type="email" id="registerEmail" required>
            </div>
            <div class="form-group">
                <label for="registerPassword">Password:</label>
                <input type="password" id="registerPassword" required>
            </div>
            <button type="submit">Register</button>
            <div id="registerMessage"></div>
        </form>
    </div>

    <script>
        document.getElementById('registerForm').addEventListener('submit', function(e) {
            e.preventDefault();
            const email = document.getElementById('registerEmail').value.trim();
            const password = document.getElementById('registerPassword').value.trim();
            const messageDiv = document.getElementById('registerMessage');

            if (!email || !password) {
                messageDiv.innerHTML = '<div class="error">Email and password are required.</div>';
                return;
            }

            // Basic email validation
            const emailRegex = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/;
            if (!emailRegex.test(email)) {
                messageDiv.innerHTML = '<div class="error">Please enter a valid email address.</div>';
                return;
            }

            // Show loading
            messageDiv.innerHTML = '<div style="color: #6c757d;">Registering...</div>';

            fetch('/api/register', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({email: email, password: password})
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    messageDiv.innerHTML = '<div class="success">' + data.message + '</div>';
                    setTimeout(() => {
                        window.location.href = '/login'; // Redirect to login page after successful registration
                    }, 1000);
                } else {
                    messageDiv.innerHTML = '<div class="error">' + data.error + '</div>';
                }
            })
            .catch(error => {
                messageDiv.innerHTML = '<div class="error">Network error. Please try again.</div>';
            });
        });
    </script>
</body>
</html>''')
    
    if not os.path.exists('templates/index.html'):
        with open('templates/index.html', 'w') as f:
            f.write('<html><body>Loading application...</body></html>')
    
    if not os.path.exists('templates/first-reset-password.html'):
        with open('templates/first-reset-password.html', 'w') as f:
            f.write('''<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>Reset Password</title>
  <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
  <meta name="viewport" content="width=device-width, initial-scale=1">
</head>
<body class="bg-light d-flex justify-content-center align-items-center vh-100">
  <div class="card shadow p-4" style="width: 100%; max-width: 400px;">
    <div class="card-header text-center">
      <h4 class="mb-0"><i class="fas fa-unlock-alt me-2"></i>Reset Password</h4>
    </div>
    <div class="card-body">
      <div id="reset-message"></div>
      <form id="firstResetForm">
        <div class="mb-3">
          <label class="form-label">New Password:</label>
          <input type="password" id="new_password" class="form-control" required>
        </div>
        <div class="mb-3">
          <label class="form-label">Confirm Password:</label>
          <input type="password" id="confirm_password" class="form-control" required>
        </div>
        <div class="d-grid">
          <button type="submit" class="btn btn-primary">
            <i class="fas fa-sync-alt me-2"></i>Reset
          </button>
        </div>
      </form>
    </div>
  </div>
  <script>
    document.getElementById('firstResetForm').addEventListener('submit', async function(e) {
      e.preventDefault();
      const newPassword = document.getElementById('new_password').value;
      const confirmPassword = document.getElementById('confirm_password').value;
      const msgDiv = document.getElementById('reset-message');
      msgDiv.innerHTML = '';
      if (newPassword !== confirmPassword) {
        msgDiv.innerHTML = '<div class="alert alert-danger">Passwords do not match.</div>';
        return;
      }
      try {
        const response = await fetch('/api/first-reset-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ new_password: newPassword })
        });
        const data = await response.json();
        if (data.success) {
          msgDiv.innerHTML = '<div class="alert alert-success">Password reset successful. Redirecting to login...</div>';
          setTimeout(() => { window.location.href = '/login'; }, 1500);
        } else {
          msgDiv.innerHTML = `<div class="alert alert-danger">${data.error || 'Reset failed'}</div>`;
        }
      } catch (error) {
        msgDiv.innerHTML = '<div class="alert alert-danger">Network error. Please try again.</div>';
      }
    });
  </script>
  <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.0/css/all.min.css" rel="stylesheet">
</body>
</html>''')
    
    app.run(debug=True, port=5000)