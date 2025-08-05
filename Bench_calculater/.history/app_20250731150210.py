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




# --- Helper Functions ---
# Add this helper function at the top with other helper functions
# Add this helper function at the top with other helper functions
def calculate_monthly_cost_for_period(resources, month_start, month_end):
    """
    Calculate the total monthly cost for EXITED resources up to a specific period.
    This calculates the cost of all resources that have exited by the end of the given month.
    """
    monthly_cost = 0
    
    for resource in resources:
        resource_end_date_str = resource.get('end_date', '')
        
        # Skip resources without end date (they haven't exited)
        if not resource_end_date_str or resource_end_date_str == 'nan' or pd.isna(resource_end_date_str):
            continue
            
        # Parse the end date
        try:
            # Handle the datetime format "2025-08-31 00:00:00"
            if isinstance(resource_end_date_str, str):
                resource_end_date = datetime.strptime(resource_end_date_str.split(' ')[0], '%Y-%m-%d')
            else:
                resource_end_date = resource_end_date_str
            
            # Include cost if resource has exited by the end of this month
            if resource_end_date <= month_end:
                ctc = resource.get('ctc', 0)
                fte = resource.get('allocation_fte', 1)
                monthly_cost += ctc * fte
        except Exception as e:
            # If we can't parse the date, skip this resource
            print(f"Error parsing date for resource {resource.get('emp_id')}: {e}")
            continue
    
    return monthly_cost

def count_exited_resources_by_month(resources, month_end):
    """
    Count the number of resources that have exited by the end of a given month.
    """
    exited_count = 0
    
    for resource in resources:
        resource_end_date_str = resource.get('end_date', '')
        
        # Skip resources without end date (they haven't exited)
        if not resource_end_date_str or resource_end_date_str == 'nan' or pd.isna(resource_end_date_str):
            continue
            
        # Parse the end date
        try:
            # Handle the datetime format "2025-08-31 00:00:00"
            if isinstance(resource_end_date_str, str):
                resource_end_date = datetime.strptime(resource_end_date_str.split(' ')[0], '%Y-%m-%d')
            else:
                resource_end_date = resource_end_date_str
            
            # Count if resource has exited by the end of this month
            if resource_end_date <= month_end:
                exited_count += 1
        except Exception as e:
            continue
    
    return exited_count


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
    return redirect('/login')

@app.route('/index')
@login_required
def main_index():
    return render_template('index.html')

@app.route('/api/upload-resources', methods=['POST'])
def upload_resources():
    try:
        file = request.files['file']
        filename = file.filename.lower()
        
        # Check for supported file formats
        if not (filename.endswith('.xlsx') or filename.endswith('.xls') or filename.endswith('.csv')):
            return jsonify({'success': False, 'error': 'Invalid file format. Please upload Excel (.xlsx, .xls) or CSV (.csv) files.'}), 400
        
        # Read the file based on its extension
        if filename.endswith('.csv'):
            df = pd.read_csv(file)
        else:
            df = pd.read_excel(file)
        
        # Validate required columns
        required_columns = ['EMP ID', 'Associate Name']
        missing_columns = [col for col in required_columns if col not in df.columns]
        if missing_columns:
            return jsonify({'success': False, 'error': f'Missing required columns: {", ".join(missing_columns)}'}), 400
        
        resources_collection.delete_many({})
        forecasts_collection.delete_many({})  # Also clear old forecasts
        resources = []
        
        for index, row in df.iterrows():
            try:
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
                monthly_cost = ctc * allocation_fte
                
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
                    'monthly_cost': monthly_cost,
                    'forecast_allocated': False,
                    'created_at': datetime.now()
                }
                resources.append(resource)
            except Exception as e:
                # Log the error but continue processing other rows
                print(f"Error processing row {index + 1}: {str(e)}")
                continue
        
        if resources:
            resources_collection.insert_many(resources)
        
        return jsonify({
            'success': True, 
            'message': f'{len(resources)} resources uploaded successfully', 
            'count': len(resources),
            'file_type': 'csv' if filename.endswith('.csv') else 'excel'
        })
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/upload-resources-bulk', methods=['POST'])
def upload_resources_bulk():
    """Upload multiple files at once"""
    try:
        files = request.files.getlist('files')
        if not files:
            return jsonify({'success': False, 'error': 'No files provided'}), 400
        
        total_resources = 0
        processed_files = 0
        errors = []
        
        for file in files:
            try:
                filename = file.filename.lower()
                
                # Check for supported file formats
                if not (filename.endswith('.xlsx') or filename.endswith('.xls') or filename.endswith('.csv')):
                    errors.append(f'{filename}: Invalid file format')
                    continue
                
                # Read the file based on its extension
                if filename.endswith('.csv'):
                    df = pd.read_csv(file)
                else:
                    df = pd.read_excel(file)
                
                # Validate required columns
                required_columns = ['EMP ID', 'Associate Name']
                missing_columns = [col for col in required_columns if col not in df.columns]
                if missing_columns:
                    errors.append(f'{filename}: Missing required columns: {", ".join(missing_columns)}')
                    continue
                
                resources = []
                for index, row in df.iterrows():
                    try:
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
                        monthly_cost = ctc * allocation_fte
                        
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
                            'monthly_cost': monthly_cost,
                            'forecast_allocated': False,
                            'created_at': datetime.now()
                        }
                        resources.append(resource)
                    except Exception as e:
                        errors.append(f'{filename} row {index + 1}: {str(e)}')
                        continue
                
                if resources:
                    resources_collection.insert_many(resources)
                    total_resources += len(resources)
                    processed_files += 1
                
            except Exception as e:
                errors.append(f'{filename}: {str(e)}')
                continue
        
        return jsonify({
            'success': True,
            'message': f'Successfully processed {processed_files} files with {total_resources} total resources',
            'processed_files': processed_files,
            'total_resources': total_resources,
            'errors': errors
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# /api/forecast (POST) - Modified
@app.route('/api/forecast', methods=['POST'])
def add_forecast():
    try:
        data = request.json
        print(f"Received forecast data: {data}")  # Log the data

        resource_allocations = data.get('resource_allocations', [])

        if not resource_allocations:
            return jsonify({'success': False, 'error': 'At least one resource allocation is required.'}), 400

        employee_ids = [alloc['emp_id'] for alloc in resource_allocations]
        resources = list(resources_collection.find({'emp_id': {'$in': employee_ids}}))

        # Calculate monthly cost considering FTE
        monthly_cost = 0
        for resource in resources:
            allocation = next((a for a in resource_allocations if a['emp_id'] == resource['emp_id']), None)
            if allocation:
                allocation_fte = allocation.get('allocation_fte', resource.get('allocation_fte', 1))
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

        try:
            # Insert the forecast
            result = forecasts_collection.insert_one(forecast)
            forecast['_id'] = str(result.inserted_id)  # Get the ID
            print(f"Inserted forecast with ID: {forecast['_id']}")

            # Update resources to mark them as allocated
            update_result = resources_collection.update_many(
                {'emp_id': {'$in': employee_ids}},
                {'$set': {'is_bench': False, 'forecast_allocated': True}}
            )
            print(f"Updated {update_result.modified_count} resources")

            return jsonify({'success': True, 'forecast': forecast}), 200  # Return 200 OK

        except Exception as db_error:
            print(f"Database error: {db_error}")
            return jsonify({'success': False, 'error': f'Database error: {str(db_error)}'}), 500

    except Exception as e:
        print(f"Error adding forecast: {str(e)}")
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

# Add this helper function at the top with other helper functions
def calculate_monthly_cost_for_period(resources, month_start, month_end):
    """
    Calculate the total monthly cost for EXITED resources up to a specific period.
    This calculates the cost of all resources that have exited by the end of the given month.
    """
    monthly_cost = 0
    
    for resource in resources:
        resource_end_date_str = resource.get('end_date', '')
        
        # Skip resources without end date (they haven't exited)
        if not resource_end_date_str or resource_end_date_str == 'nan' or pd.isna(resource_end_date_str):
            continue
            
        # Parse the end date
        try:
            # Handle the datetime format "2025-08-31 00:00:00"
            if isinstance(resource_end_date_str, str):
                resource_end_date = datetime.strptime(resource_end_date_str.split(' ')[0], '%Y-%m-%d')
            else:
                resource_end_date = resource_end_date_str
            
            # Include cost if resource has exited by the end of this month
            if resource_end_date <= month_end:
                ctc = resource.get('ctc', 0)
                fte = resource.get('allocation_fte', 1)
                monthly_cost += ctc * fte
        except Exception as e:
            # If we can't parse the date, skip this resource
            print(f"Error parsing date for resource {resource.get('emp_id')}: {e}")
            continue
    
    return monthly_cost
# Replace the existing /api/calculate-metrics route
@app.route('/api/calculate-metrics', methods=['GET'])
def calculate_metrics():
    try:
        # Get month parameter if provided
        selected_month = request.args.get('month', 'current')
        
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        total_resources = len(resources)
        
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
            
            # Calculate total cost month by month
            if min_date and max_date:
                current_month = datetime(min_date.year, min_date.month, 1)
                end_month = datetime(max_date.year, max_date.month, 1)
                months_count = 0
                
                while current_month <= end_month:
                    month_start = current_month
                    if current_month.month == 12:
                        month_end = datetime(current_month.year + 1, 1, 1) - timedelta(days=1)
                    else:
                        month_end = datetime(current_month.year, current_month.month + 1, 1) - timedelta(days=1)
                    
                    # Calculate cost for this specific month
                    month_cost = calculate_monthly_cost_for_period(resources, month_start, month_end)
                    total_cost += month_cost
                    
                    # Move to next month
                    if current_month.month == 12:
                        current_month = datetime(current_month.year + 1, 1, 1)
                    else:
                        current_month = datetime(current_month.year, current_month.month + 1, 1)
                    months_count += 1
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
            
            # Calculate cost for current month considering resource end dates
            total_monthly_cost = calculate_monthly_cost_for_period(resources, month_start, month_end)
            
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
                    
                    # Calculate cost for this specific month
                    total_monthly_cost = calculate_monthly_cost_for_period(resources, month_start, month_end)
                    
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





# --- Metrics Calculation ---
# Replace the existing /api/monthly-metrics route
@app.route('/api/monthly-metrics', methods=['GET'])
def get_monthly_metrics():
    try:
        print(f"Monthly metrics API called from: {request.remote_addr}")
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        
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
            
            # Calculate cost for this specific month (accounting for resource exits)
            month_cost = calculate_monthly_cost_for_period(resources, month_start, month_end)
            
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
                'cost': month_cost,  # Now dynamic based on active resources
                'profit_loss': month_revenue - month_cost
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
    """Render the first-time password reset page"""
    if 'email' not in session or not session.get('authenticated'):
        return redirect(url_for('login_page'))
    return render_template('first-reset-password.html')

@app.route('/api/reset-password', methods=['POST'])
def api_reset_password():
    """Handle password reset for first-time login"""
    try:
        if 'email' not in session or not session.get('authenticated'):
            return jsonify({'success': False, 'error': 'Authentication required'}), 401
        email = session['email']
        data = request.json
        new_password = data.get('new_password', '')
        confirm_password = data.get('confirm_password', '')
        if not new_password or not confirm_password:
            return jsonify({'success': False, 'error': 'New password and confirmation are required'}), 400
        if new_password != confirm_password:
            return jsonify({'success': False, 'error': 'Passwords do not match'}), 400
        hashed_password = generate_password_hash(new_password)
        result = users_collection.update_one(
            {'email': email},
            {'$set': {'password': hashed_password, 'is_first_login': False}}
        )
        if result.modified_count == 0:
            return jsonify({'success': False, 'error': 'User not found or update failed'}), 404
        session.clear()
        return jsonify({'success': True, 'message': 'Password reset successfully. Please log in again.'})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

from flask import request, jsonify
import pandas as pd

@app.route('/upload-single', methods=['POST'])
def upload_single():
    file = request.files.get('file')
    if not file:
        return jsonify({'success': False, 'message': 'No file uploaded'})

    try:
        # Read the Excel/CSV file
        if file.filename.endswith('.csv'):
            df = pd.read_csv(file)
        else:
            df = pd.read_excel(file)

        # Assume first row is the resource
        first = df.iloc[0]

        # Extract fields
        resource = {
            "empId": str(first.get("EMP ID", "")),
            "name": first.get("NAME", ""),
            "designation": first.get("DESIGNATION", ""),
            "experience": first.get("EXPERIENCE", 0),
            "band": first.get("BAND", ""),
            "location": first.get("LOCATION", ""),
            "technology": first.get("TECHNOLOGY", ""),
            "ctc": first.get("CTC", 0),
            "fte": first.get("FTE", 1),
            "cost": first.get("COST", 0),
            "exitDate": str(first.get("EXIT DATE", "")),
        }

        # Save to DB or memory (if applicable) here...

        return jsonify({'success': True, 'resource': resource})
    
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})



@app.route('/api/add-resource', methods=['POST'])
@login_required
def add_resource():
    try:
        data = request.json

        if not data:
            return jsonify({'success': False, 'error': 'No input data provided.'}), 400

        # Normalize input into list
        resources_input = data if isinstance(data, list) else [data]

        added_resources = []
        errors = []

        for entry in resources_input:
            try:
                # Basic validation
                emp_id = entry.get('emp_id')
                associate_name = entry.get('associate_name')
                if not emp_id or not associate_name:
                    raise ValueError('Employee ID and Associate Name are required.')

                # Check for duplicates
                if resources_collection.find_one({'emp_id': emp_id}):
                    raise ValueError(f"Resource with EMP ID {emp_id} already exists.")

                end_date = parse_date(entry.get('end_date', ''))
                is_bench = (
                    entry.get('emp_billability') == 'Bench' or
                    pd.isna(entry.get('end_date')) or
                    entry.get('allocation_status') != 'Active' or
                    (end_date and end_date < datetime.now())
                )

                allocation_fte = safe_float(entry.get('allocation_fte'), 1)
                billable_fte = safe_float(entry.get('billable_fte'), 1)
                ctc = safe_float(entry.get('ctc'))
                monthly_cost = ctc * allocation_fte

                resource = {
                    'emp_id': safe_str(emp_id),
                    'associate_name': safe_str(associate_name),
                    'hire_date': safe_str(entry.get('hire_date')),
                    'exp_at_hire': safe_float(entry.get('exp_at_hire')),
                    'relevant_exp': safe_float(entry.get('relevant_exp')),
                    'prowess_tenure': safe_float(entry.get('prowess_tenure')),
                    'total_exp': safe_float(entry.get('total_exp')),
                    'resource_manager': safe_str(entry.get('resource_manager')),
                    'employment_type': safe_str(entry.get('employment_type')),
                    'department': safe_str(entry.get('department')),
                    'practice': safe_str(entry.get('practice')),
                    'technology': safe_str(entry.get('technology')),
                    'sub_project': safe_str(entry.get('sub_project')),
                    'emp_billability': safe_str(entry.get('emp_billability')),
                    'start_date': safe_str(entry.get('start_date')),
                    'end_date': safe_str(entry.get('end_date')),
                    'allocation_fte': allocation_fte,
                    'billable_fte': billable_fte,
                    'ctc': ctc,
                    'allocated_project_cost': safe_float(entry.get('allocated_project_cost')),
                    'allocation_status': safe_str(entry.get('allocation_status', 'Bench')),
                    'revenue': safe_float(entry.get('revenue')),
                    'probability_indicator': safe_float(entry.get('probability_indicator')),
                    'billability_weightage': safe_str(entry.get('billability_weightage', '1.0')),
                    'project_manager': safe_str(entry.get('project_manager')),
                    'project_type': safe_str(entry.get('project_type')),
                    'base_location': safe_str(entry.get('base_location')),
                    'designation': safe_str(entry.get('designation')),
                    'category': safe_str(entry.get('category')),
                    'exp_range': safe_str(entry.get('exp_range')),
                    'band': safe_str(entry.get('band')),
                    'is_bench': is_bench,
                    'monthly_cost': monthly_cost,
                    'forecast_allocated': False,
                    'created_at': datetime.now()
                }

                result = resources_collection.insert_one(resource)
                resource['_id'] = str(result.inserted_id)
                added_resources.append(serialize_doc(resource))

            except Exception as e:
                errors.append({'emp_id': entry.get('emp_id'), 'error': str(e)})

        if not added_resources and errors:
            return jsonify({'success': False, 'error': 'All records failed', 'details': errors}), 400

        return jsonify({
            'success': True,
            'message': f'{len(added_resources)} resource(s) added successfully.',
            'added': added_resources,
            'errors': errors
        }), 200

    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/update-resource/<emp_id>', methods=['PUT'])
@login_required
def update_resource(emp_id):
    try:
        data = request.json
        if not data:
            return jsonify({'success': False, 'error': 'No data provided.'}), 400
        
        # Check if resource exists
        existing_resource = resources_collection.find_one({'emp_id': emp_id})
        if not existing_resource:
            return jsonify({'success': False, 'error': f"Resource with EMP ID {emp_id} not found."}), 404
        
        end_date = parse_date(data.get('end_date', ''))
        is_bench = (
            data.get('emp_billability') == 'Bench' or
            pd.isna(data.get('end_date')) or
            data.get('allocation_status') != 'Active' or
            (end_date and end_date < datetime.now())
        )
        
        # Get FTE values
        allocation_fte = safe_float(data.get('allocation_fte'), 1)
        billable_fte = safe_float(data.get('billable_fte'), 1)
        ctc = safe_float(data.get('ctc'))
        
        # Calculate monthly cost based on Allocation FTE
        monthly_cost = ctc * allocation_fte
        
        update_data = {
            'associate_name': safe_str(data.get('associate_name')),
            'hire_date': safe_str(data.get('hire_date')),
            'exp_at_hire': safe_float(data.get('exp_at_hire')),
            'relevant_exp': safe_float(data.get('relevant_exp')),
            'prowess_tenure': safe_float(data.get('prowess_tenure')),
            'total_exp': safe_float(data.get('total_exp')),
            'resource_manager': safe_str(data.get('resource_manager')),
            'employment_type': safe_str(data.get('employment_type')),
            'department': safe_str(data.get('department')),
            'practice': safe_str(data.get('practice')),
            'technology': safe_str(data.get('technology')),
            'sub_project': safe_str(data.get('sub_project')),
            'emp_billability': safe_str(data.get('emp_billability')),
            'start_date': safe_str(data.get('start_date')),
            'end_date': safe_str(data.get('end_date')),
            'allocation_fte': allocation_fte,
            'billable_fte': billable_fte,
            'ctc': ctc,
            'allocated_project_cost': safe_float(data.get('allocated_project_cost')),
            'allocation_status': safe_str(data.get('allocation_status', 'Bench')),
            'revenue': safe_float(data.get('revenue')),
            'probability_indicator': safe_float(data.get('probability_indicator')),
            'billability_weightage': safe_str(data.get('billability_weightage', '1.0')),
            'project_manager': safe_str(data.get('project_manager')),
            'project_type': safe_str(data.get('project_type')),
            'base_location': safe_str(data.get('base_location')),
            'designation': safe_str(data.get('designation')),
            'category': safe_str(data.get('category')),
            'exp_range': safe_str(data.get('exp_range')),
            'band': safe_str(data.get('band')),
            'is_bench': is_bench,
            'monthly_cost': monthly_cost,
            'updated_at': datetime.now()
        }
        
        result = resources_collection.update_one(
            {'emp_id': emp_id},
            {'$set': update_data}
        )
        
        if result.modified_count > 0:
            updated_resource = resources_collection.find_one({'emp_id': emp_id})
            return jsonify({'success': True, 'message': 'Resource updated successfully', 'resource': serialize_doc(updated_resource)})
        else:
            return jsonify({'success': False, 'error': 'No changes made to resource.'}), 400
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/delete-resource/<emp_id>', methods=['DELETE'])
@login_required
def delete_resource(emp_id):
    
    try:
        # Check if resource exists
        existing_resource = resources_collection.find_one({'emp_id': emp_id})
        if not existing_resource:
            return jsonify({'success': False, 'error': f"Resource with EMP ID {emp_id} not found."}), 404
        
        # Check if resource is allocated to any forecast
        forecasts = list(forecasts_collection.find({'resource_allocations.emp_id': emp_id}))
        if forecasts:
            return jsonify({'success': False, 'error': f"Cannot delete resource {emp_id} as it is allocated to {len(forecasts)} forecast(s)."}), 400
        
        result = resources_collection.delete_one({'emp_id': emp_id})
        
        if result.deleted_count > 0:
            return jsonify({'success': True, 'message': 'Resource deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Failed to delete resource.'}), 500
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
    
    


@app.route('/api/upload-single-resource', methods=['POST'])
@login_required
def upload_single_resource():
    try:
        print("🔔 Incoming request to /api/upload-single-resource")
        print("📦 Raw request data:", request.data)

        data = request.get_json(force=True)
        if not isinstance(data, list):
            return jsonify({'success': False, 'message': 'Invalid data format, expected a list'}), 400

        inserted = []
        errors = []

        for entry in data:
            try:
                print("🧾 Processing entry:", entry)

                emp_id = entry.get('emp_id')
                associate_name = entry.get('associate_name')
                if not emp_id or not associate_name:
                    errors.append({'emp_id': emp_id, 'error': 'EMP ID and Name are required.'})
                    continue

                # Duplicate check
                if resources_collection.find_one({'emp_id': emp_id}):
                    errors.append({'emp_id': emp_id, 'error': f'Resource with EMP ID {emp_id} already exists.'})
                    continue

                # Safe date parsing
                try:
                    end_date = parse_date(entry.get('end_date', ''))
                except:
                    end_date = None

                is_bench = (
                    entry.get('empbillability', 'Bench') == 'Bench' or
                    not entry.get('end_date') or
                    (end_date and end_date < datetime.now())
                )

                allocation_fte = safe_float(entry.get('allocation_fte'), 1)
                ctc = safe_float(entry.get('ctc'))
                monthly_cost = ctc * allocation_fte

                resource = {
                    'emp_id': safe_str(emp_id),
                    'associate_name': safe_str(associate_name),
                    'hire_date': safe_str(entry.get('hire_date', '')),
                    'exp_at_hire': safe_float(entry.get('exp_at_hire_in_yrs', 0)),
                    'relevant_exp': safe_float(entry.get('relevant_exp', 0)),
                    'prowess_tenure': safe_float(entry.get('prowess_tenure', 0)),
                    'total_exp': safe_float(entry.get('total_exp', 0)),
                    'resource_manager': safe_str(entry.get('resource_manager', '')),
                    'employment_type': safe_str(entry.get('employment_type', '')),
                    'department': safe_str(entry.get('department', '')),
                    'practice': safe_str(entry.get('practice', '')),
                    'technology': safe_str(entry.get('technology', '')),
                    'client': safe_str(entry.get('client', '')),
                    'project': safe_str(entry.get('project', '')),
                    'sub_project': safe_str(entry.get('sub_project', '')),
                    'emp_billability': safe_str(entry.get('empbillability', 'Bench')),
                    'start_date': safe_str(entry.get('start_date', '')),
                    'end_date': safe_str(entry.get('end_date', '')),
                    'allocation_fte': allocation_fte,
                    'billable_fte': safe_float(entry.get('billable_fte', 1)),
                    'ctc': ctc,
                    'allocated_project_cost': safe_float(entry.get('allocated_project_cost', 0)),
                    'allocation_status': safe_str(entry.get('allocation_status', 'Bench')),
                    'revenue': safe_float(entry.get('revenue_channel', 0)),
                    'probability_indicator': safe_float(entry.get('revenue_probability_indicator', 0)),
                    'billability_weightage': safe_str(entry.get('billability_weightage', '1.0')),
                    'project_manager': safe_str(entry.get('project_manager', '')),
                    'project_type': safe_str(entry.get('project_type', '')),
                    'salary_weightage': safe_str(entry.get('salary_weightage', '')),
                    'overhead_cost_weightage': safe_str(entry.get('overhead_cost_weightage', '')),
                    'base_location': safe_str(entry.get('base_location', '')),
                    'designation': safe_str(entry.get('designation', '')),
                    'category': safe_str(entry.get('category', '')),
                    'exp_range': safe_str(entry.get('exp_range', '')),
                    'source': safe_str(entry.get('source', '')),
                    'client_category': safe_str(entry.get('client_category', '')),
                    'icp_category': safe_str(entry.get('icp_category', '')),
                    'prowess_entity': safe_str(entry.get('prowess_entity', '')),
                    'band': safe_str(entry.get('band', '')),
                    'project_name_as_per_netsuite': safe_str(entry.get('project_name_as_per_netsuite', '')),
                    'is_bench': is_bench,
                    'monthly_cost': monthly_cost,
                    'forecast_allocated': False,
                    'created_at': datetime.now()
                }

                result = resources_collection.insert_one(resource)
                resource['_id'] = str(result.inserted_id)
                inserted.append(resource)

            except Exception as e:
                print("❌ Error inserting resource:", e)
                errors.append({'emp_id': entry.get('emp_id'), 'error': str(e)})

        if not inserted and errors:
            return jsonify({'success': False, 'error': 'All records failed', 'details': errors}), 400

        return jsonify({
            'success': True,
            'message': f'{len(inserted)} resource(s) uploaded successfully.',
            'added': inserted,
            'errors': errors
        }), 200

    except Exception as e:
        import traceback
        print("🔥 Server Exception:\n", traceback.format_exc())
        return jsonify({'success': False, 'message': 'Server error: ' + str(e)}), 500


@app.route('/api/forecasts', methods=['GET'])
def get_all_forecasts():
    try:
        forecasts = list(forecasts_collection.find().sort("created_at", -1))
        for f in forecasts:
            f['_id'] = str(f['_id'])
        return jsonify({'success': True, 'forecasts': forecasts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

# Add a route for profile setup (where first-time users should go)
if __name__ == '__main__':
    if not os.path.exists('templates'):
        os.makedirs('templates')
    
    # Create login template if it doesn't exist
   
    
    app.run(debug=True, host='0.0.0.0', port=5500)