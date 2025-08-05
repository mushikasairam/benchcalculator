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

# --- Main Routes ---
@app.route('/')
def index():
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
            
            # Get FTE values
            allocation_fte = safe_float(row.get('Allocation FTE'), 1)
            billable_fte = safe_float(row.get('Billable FTE'), 1)
            ctc = safe_float(row.get('CTC'))
            
            # Calculate monthly cost based on Allocation FTE
            # Monthly cost = CTC * Allocation FTE
            # CTC is already monthly in the data
            monthly_cost = ctc * allocation_fte
            
            # Debug print for first few records
            if _ < 5:
                print(f"Resource {safe_str(row.get('EMP ID'))}: CTC={ctc}, FTE={allocation_fte}, Monthly Cost={monthly_cost}")
            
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
                'allocation_fte': allocation_fte,
                'billable_fte': billable_fte,
                'ctc': ctc,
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
                'monthly_cost': monthly_cost,  # Updated to use FTE calculation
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
def get_resources():
    try:
        # Get filter parameters
        filter_type = request.args.get('filter', 'all')
        
        # Build query based on filter
        query = {}
        if filter_type == 'bench':
            query['is_bench'] = True
        elif filter_type == 'allocated':
            query['is_bench'] = False
        elif filter_type == 'available':
            # Available resources are those on bench or not forecast allocated
            query['$or'] = [
                {'is_bench': True},
                {'forecast_allocated': {'$ne': True}}
            ]
        
        resources_cursor = resources_collection.find(query)
        serialized_resources = [serialize_doc(doc) for doc in resources_cursor]
        return jsonify({'success': True, 'resources': serialized_resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# --- Forecast CRUD Operations ---
@app.route('/api/forecast', methods=['POST'])
def add_forecast():
    try:
        data = request.json
        resource_allocations = data.get('resource_allocations', [])
        
        if not resource_allocations:
            return jsonify({'success': False, 'error': 'At least one resource allocation is required.'}), 400

        employee_ids = [alloc['emp_id'] for alloc in resource_allocations]
        resources = list(resources_collection.find({'emp_id': {'$in': employee_ids}}))
        
        # Calculate monthly cost considering FTE
        monthly_cost = 0
        for resource in resources:
            # Find the allocation for this resource
            allocation = next((a for a in resource_allocations if a['emp_id'] == resource['emp_id']), None)
            if allocation:
                # Use the allocation FTE for cost calculation
                allocation_fte = allocation.get('allocation_fte', resource.get('allocation_fte', 1))
                # CTC is already monthly, so just multiply by FTE
                monthly_cost += resource.get('ctc', 0) * allocation_fte
        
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
def update_forecast(forecast_id):
    try:
        data = request.json
        resource_allocations = data.get('resource_allocations', [])

        if not resource_allocations:
            return jsonify({'success': False, 'error': 'At least one resource allocation is required.'}), 400

        # Get the old forecast to release previous resources
        old_forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        if not old_forecast:
            return jsonify({'success': False, 'error': 'Forecast not found'}), 404
            
        # Release old resources back to bench
        old_employee_ids = [alloc['emp_id'] for alloc in old_forecast.get('resource_allocations', [])]
        resources_collection.update_many(
            {'emp_id': {'$in': old_employee_ids}}, 
            {'$set': {'is_bench': True, 'forecast_allocated': False}}
        )

        # Calculate new metrics
        total_monthly_revenue = sum(alloc.get('monthly_revenue', 0) for alloc in resource_allocations)
        new_employee_ids = [alloc['emp_id'] for alloc in resource_allocations]
        resources = list(resources_collection.find({'emp_id': {'$in': new_employee_ids}}))
        
        # Calculate monthly cost considering FTE
        monthly_cost = 0
        for resource in resources:
            # Find the allocation for this resource
            allocation = next((a for a in resource_allocations if a['emp_id'] == resource['emp_id']), None)
            if allocation:
                # Use the allocation FTE for cost calculation
                allocation_fte = allocation.get('allocation_fte', resource.get('allocation_fte', 1))
                # CTC is already monthly, so just multiply by FTE
                monthly_cost += resource.get('ctc', 0) * allocation_fte
        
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
        
        # Update the forecast
        result = forecasts_collection.update_one({'_id': ObjectId(forecast_id)}, {'$set': update_data})
        
        # Allocate new resources
        resources_collection.update_many(
            {'emp_id': {'$in': new_employee_ids}}, 
            {'$set': {'is_bench': False, 'forecast_allocated': True}}
        )
        
        updated_forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        return jsonify({'success': True, 'forecast': serialize_doc(updated_forecast)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
        
@app.route('/api/forecasts', methods=['GET'])
def get_forecasts():
    try:
        forecasts_cursor = forecasts_collection.find().sort('created_at', -1)
        serialized_forecasts = [serialize_doc(doc) for doc in forecasts_cursor]
        return jsonify({'success': True, 'forecasts': serialized_forecasts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast/<forecast_id>', methods=['DELETE'])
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

# --- Metrics Calculation ---
@app.route('/api/calculate-metrics', methods=['GET'])
def calculate_metrics():
    try:
        # Get month parameter if provided
        selected_month = request.args.get('month', 'current')
        
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        total_resources = len(resources)
        
        # Calculate total monthly cost considering FTE for all resources
        total_monthly_cost = 0
        for resource in resources:
            # Calculate monthly cost as CTC * FTE directly
            ctc = resource.get('ctc', 0)
            fte = resource.get('allocation_fte', 1)
            calculated_monthly_cost = ctc * fte
            total_monthly_cost += calculated_monthly_cost
        
        print(f"Total monthly cost with FTE: {total_monthly_cost}")  # Debug log
        print(f"Number of resources: {len(resources)}")  # Debug log
        
        if selected_month == 'all':
            # Calculate metrics for entire project period across ALL projects
            total_revenue = 0
            total_cost = 0
            
            # Get the overall date range from ALL forecasts
            min_date = None
            max_date = None
            
            for forecast in forecasts:
                # Add total project revenue from each forecast
                total_revenue += forecast.get('total_project_revenue', 0)
                
                # Find the earliest and latest dates across all projects
                for allocation in forecast.get('resource_allocations', []):
                    start_date_str = allocation.get('start_date', '')
                    end_date_str = allocation.get('end_date', '')
                    
                    if start_date_str:
                        try:
                            start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
                            if min_date is None or start_date < min_date:
                                min_date = start_date
                        except:
                            pass
                    
                    if end_date_str:
                        try:
                            end_date = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
                            if max_date is None or end_date > max_date:
                                max_date = end_date
                        except:
                            pass
            
            # Calculate total months span and total cost
            if min_date and max_date:
                # Calculate number of months from earliest to latest date
                months_count = (max_date.year - min_date.year) * 12 + (max_date.month - min_date.month) + 1
                total_cost = total_monthly_cost * months_count
            else:
                months_count = 0
                total_cost = 0
            
            # All resources that are in any forecast are considered allocated
            allocated_in_forecast_ids = set()
            for forecast in forecasts:
                for allocation in forecast.get('resource_allocations', []):
                    allocated_in_forecast_ids.add(allocation.get('emp_id'))
            
            allocated_count = len(allocated_in_forecast_ids)
            bench_count = total_resources - allocated_count
            utilization = (allocated_count / total_resources * 100) if total_resources > 0 else 0
            profit_loss = total_revenue - total_cost
            
            # Format the period string
            if min_date and max_date:
                period_str = f"{min_date.strftime('%b %Y')} to {max_date.strftime('%b %Y')} ({months_count} months)"
            else:
                period_str = "No active projects"
            
            metrics = {
                'total_resources': total_resources,
                'allocated_resources': allocated_count,
                'bench_count': bench_count,
                'utilization': round(utilization, 2),
                'total_revenue': round(total_revenue, 2),
                'total_monthly_cost': round(total_cost, 2),  # This is now total cost for all months
                'profit_loss': round(profit_loss, 2),
                'status': 'Profit' if profit_loss >= 0 else 'Loss',
                'period': period_str,
                'view_type': 'Complete Project',
                'total_projects': len(forecasts),
                'months_span': months_count
            }
        elif selected_month == 'current':
            # Current month metrics
            total_forecast_revenue = 0
            allocated_in_forecast_ids = set()
            
            # Get current date
            current_date = datetime.now()
            month_start = current_date.replace(day=1)
            if current_date.month == 12:
                month_end = current_date.replace(year=current_date.year + 1, month=1, day=1) - timedelta(days=1)
            else:
                month_end = current_date.replace(month=current_date.month + 1, day=1) - timedelta(days=1)
            
            # Calculate revenue for current month from all active projects
            for forecast in forecasts:
                for allocation in forecast.get('resource_allocations', []):
                    start_date_str = allocation.get('start_date', '')
                    end_date_str = allocation.get('end_date', '')
                    
                    if start_date_str and end_date_str:
                        try:
                            start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
                            end_date = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
                            
                            # Check if allocation is active in current month
                            if start_date <= month_end and end_date >= month_start:
                                total_forecast_revenue += allocation.get('monthly_revenue', 0)
                                allocated_in_forecast_ids.add(allocation.get('emp_id'))
                        except:
                            pass
            
            # Add existing project revenue
            existing_project_revenue = 0
            for r in resources:
                if not r.get('is_bench') and r.get('emp_id') not in allocated_in_forecast_ids:
                    existing_project_revenue += r.get('revenue', 0)
            
            total_revenue = total_forecast_revenue + existing_project_revenue
            profit_loss = total_revenue - total_monthly_cost
            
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
                'period': 'per month',
                'view_type': 'Current Month'
            }
        else:
            # Specific month metrics
            try:
                # Parse the month parameter (format: "YYYY-MM")
                month_parts = selected_month.split('-')
                if len(month_parts) == 2:
                    year = int(month_parts[0])
                    month = int(month_parts[1])
                    
                    month_start = datetime(year, month, 1)
                    if month == 12:
                        month_end = datetime(year + 1, 1, 1) - timedelta(days=1)
                    else:
                        month_end = datetime(year, month + 1, 1) - timedelta(days=1)
                    
                    # Calculate metrics for this specific month
                    month_revenue = 0
                    allocated_in_month_ids = set()
                    
                    for forecast in forecasts:
                        for allocation in forecast.get('resource_allocations', []):
                            start_date_str = allocation.get('start_date', '')
                            end_date_str = allocation.get('end_date', '')
                            
                            if start_date_str and end_date_str:
                                try:
                                    start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
                                    end_date = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
                                    
                                    # Check if allocation is active in this specific month
                                    if start_date <= month_end and end_date >= month_start:
                                        month_revenue += allocation.get('monthly_revenue', 0)
                                        allocated_in_month_ids.add(allocation.get('emp_id'))
                                except:
                                    pass
                    
                    allocated_count = len(allocated_in_month_ids)
                    bench_count = total_resources - allocated_count
                    utilization = (allocated_count / total_resources * 100) if total_resources > 0 else 0
                    profit_loss = month_revenue - total_monthly_cost
                    
                    metrics = {
                        'total_resources': total_resources,
                        'allocated_resources': allocated_count,
                        'bench_count': bench_count,
                        'utilization': round(utilization, 2),
                        'total_revenue': round(month_revenue, 2),
                        'total_monthly_cost': round(total_monthly_cost, 2),
                        'profit_loss': round(profit_loss, 2),
                        'status': 'Profit' if profit_loss >= 0 else 'Loss',
                        'period': month_start.strftime('%b %Y'),
                        'view_type': month_start.strftime('%b %Y')
                    }
                else:
                    # Fallback to current month if format is invalid
                    return calculate_metrics()
            except Exception as e:
                print(f"Error parsing month: {e}")
                # Fallback to current month
                return calculate_metrics()
        
        return jsonify({'success': True, 'metrics': metrics})
    except Exception as e:
        print(f"Error in calculate metrics: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/monthly-metrics', methods=['GET'])
def get_monthly_metrics():
    try:
        print(f"Monthly metrics API called from: {request.remote_addr}")
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        
        # Calculate total monthly cost with FTE consideration
        total_monthly_cost = 0
        for resource in resources:
            # Calculate monthly cost as CTC * FTE directly
            ctc = resource.get('ctc', 0)
            fte = resource.get('allocation_fte', 1)
            calculated_monthly_cost = ctc * fte
            total_monthly_cost += calculated_monthly_cost
        
        print(f"Monthly metrics - Total monthly cost: {total_monthly_cost}")  # Debug log
        
        # Determine the date range based on actual forecast data
        min_date = None
        max_date = None
        
        # Find the earliest and latest dates from all forecasts
        for forecast in forecasts:
            for allocation in forecast.get('resource_allocations', []):
                start_date_str = allocation.get('start_date', '')
                end_date_str = allocation.get('end_date', '')
                
                if start_date_str:
                    try:
                        start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
                        if min_date is None or start_date < min_date:
                            min_date = start_date
                    except:
                        pass
                
                if end_date_str:
                    try:
                        end_date = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
                        if max_date is None or end_date > max_date:
                            max_date = end_date
                    except:
                        pass
        
        # If no dates found, use default range
        if min_date is None:
            min_date = datetime(2025, 7, 1)  # July 2025 based on your data
        if max_date is None:
            max_date = datetime(2026, 3, 31)  # March 2026
        
        # Generate monthly data from min to max date
        monthly_data = []
        current_month = datetime(min_date.year, min_date.month, 1)
        end_month = datetime(max_date.year, max_date.month, 1)
        
        # Limit to 12 months for display
        months_count = 0
        while current_month <= end_month and months_count < 12:
            month_start = current_month
            # Calculate month end
            if current_month.month == 12:
                month_end = datetime(current_month.year + 1, 1, 1) - timedelta(days=1)
            else:
                month_end = datetime(current_month.year, current_month.month + 1, 1) - timedelta(days=1)
            
            # Calculate revenue for this month
            month_revenue = 0
            
            for forecast in forecasts:
                for allocation in forecast.get('resource_allocations', []):
                    start_date_str = allocation.get('start_date', '')
                    end_date_str = allocation.get('end_date', '')
                    monthly_rev = allocation.get('monthly_revenue', 0)
                    
                    if start_date_str and end_date_str:
                        try:
                            start_date = datetime.strptime(start_date_str[:10], '%Y-%m-%d')
                            end_date = datetime.strptime(end_date_str[:10], '%Y-%m-%d')
                            
                            # Check if this allocation is active during this month
                            if start_date <= month_end and end_date >= month_start:
                                month_revenue += monthly_rev
                        except:
                            pass
            
            # Add data for this month
            month_label = current_month.strftime('%b %Y')
            monthly_data.append({
                'month': month_label,
                'revenue': month_revenue,
                'cost': total_monthly_cost,  # This remains constant
                'profit_loss': month_revenue - total_monthly_cost
            })
            
            # Move to next month
            if current_month.month == 12:
                current_month = datetime(current_month.year + 1, 1, 1)
            else:
                current_month = datetime(current_month.year, current_month.month + 1, 1)
            months_count += 1
        
        return jsonify({'success': True, 'monthly_data': monthly_data})
    except Exception as e:
        print(f"Error in monthly metrics: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/debug-forecasts', methods=['GET'])
def debug_forecasts():
    try:
        forecasts = list(forecasts_collection.find())
        debug_info = []
        
        for forecast in forecasts:
            forecast_info = {
                'project_name': forecast.get('project_name'),
                'monthly_revenue': forecast.get('monthly_revenue'),
                'allocations': []
            }
            
            for alloc in forecast.get('resource_allocations', []):
                forecast_info['allocations'].append({
                    'resource': alloc.get('associate_name'),
                    'start_date': alloc.get('start_date'),
                    'end_date': alloc.get('end_date'),
                    'monthly_revenue': alloc.get('monthly_revenue')
                })
            
            debug_info.append(forecast_info)
        
        return jsonify({'success': True, 'forecasts': debug_info, 'count': len(forecasts)})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/test', methods=['GET'])
def test_connection():
    return jsonify({
        'success': True,
        'message': 'Connection successful',
        'client_ip': request.remote_addr,
        'server_time': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    })

@app.route('/api/debug-resources', methods=['GET'])
def debug_resources():
    try:
        resources = list(resources_collection.find().limit(10))
        debug_info = []
        total_cost_stored = 0
        total_cost_calculated = 0
        
        for resource in resources:
            ctc = resource.get('ctc', 0)
            fte = resource.get('allocation_fte', 1)
            stored_monthly_cost = resource.get('monthly_cost', 0)
            calculated_monthly_cost = ctc * fte
            
            total_cost_stored += stored_monthly_cost
            total_cost_calculated += calculated_monthly_cost
            
            debug_info.append({
                'emp_id': resource.get('emp_id'),
                'name': resource.get('associate_name'),
                'ctc': ctc,
                'allocation_fte': fte,
                'stored_monthly_cost': stored_monthly_cost,
                'calculated_monthly_cost': calculated_monthly_cost,
                'match': stored_monthly_cost == calculated_monthly_cost
            })
        
        # Get total count
        total_resources = resources_collection.count_documents({})
        
        return jsonify({
            'success': True, 
            'sample_resources': debug_info,
            'total_resources': total_resources,
            'total_cost_from_stored': total_cost_stored,
            'total_cost_from_calculation': total_cost_calculated,
            'sample_size': len(debug_info)
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/fix-monthly-costs', methods=['POST'])
def fix_monthly_costs():
    try:
        resources = list(resources_collection.find())
        updated_count = 0
        total_monthly_cost = 0
        
        for resource in resources:
            ctc = resource.get('ctc', 0)
            fte = resource.get('allocation_fte', 1)
            correct_monthly_cost = ctc * fte
            
            # Update the resource with correct monthly cost
            resources_collection.update_one(
                {'_id': resource['_id']},
                {'$set': {'monthly_cost': correct_monthly_cost}}
            )
            updated_count += 1
            total_monthly_cost += correct_monthly_cost
        
        return jsonify({
            'success': True,
            'updated_resources': updated_count,
            'total_monthly_cost_with_fte': total_monthly_cost,
            'message': f'Successfully updated monthly costs for {updated_count} resources'
        })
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