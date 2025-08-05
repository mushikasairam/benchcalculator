from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from pymongo import MongoClient
from datetime import datetime, timedelta
import pandas as pd
import json
from bson import ObjectId
from dateutil import parser

app = Flask(__name__)
CORS(app)

# MongoDB connection
client = MongoClient('mongodb://localhost:27017/')
db = client['bench_calculator']
resources_collection = db['resources']
forecasts_collection = db['forecasts']

# Helper function to convert ObjectId to string
def serialize_doc(doc):
    if doc:
        doc['_id'] = str(doc['_id'])
    return doc

# Helper function to parse date safely
def parse_date(date_str):
    if pd.isna(date_str) or date_str == '':
        return None
    try:
        if isinstance(date_str, str):
            return parser.parse(date_str)
        return date_str
    except:
        return None

# Helper function to safely convert to string
def safe_str(value, default=''):
    if pd.isna(value):
        return default
    return str(value)

# Helper function to safely convert to float
def safe_float(value, default=0):
    if pd.isna(value) or value == '' or value == '-':
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/upload-resources', methods=['POST'])
def upload_resources():
    try:
        file = request.files['file']
        if file.filename.endswith('.xlsx') or file.filename.endswith('.xls'):
            df = pd.read_excel(file)
            
            # Clear existing resources
            resources_collection.delete_many({})
            
            resources = []
            for _, row in df.iterrows():
                # Parse dates
                end_date = parse_date(row.get('End Date', ''))
                
                # Determine if resource is on bench
                is_bench = False
                if row.get('EmpBillability') == 'Bench' or pd.isna(row.get('End Date')) or row.get('Allocation Status') != 'Active':
                    is_bench = True
                elif end_date and end_date < datetime.now():
                    is_bench = True
                
                resource = {
                    'pid': safe_str(row.get('PID')),
                    'client_id': safe_str(row.get('Client ID')),
                    'emp_id': safe_str(row.get('EMP ID')),
                    'associate_name': safe_str(row.get('Associate Name')),
                    'hire_date': safe_str(row.get('Hire Date')),
                    'exp_at_hire': safe_float(row.get('Exp @ Hire (in yrs)')),
                    'relevant_exp': safe_float(row.get('Relevant Exp')),
                    'prowess_tenure': safe_float(row.get('Prowess Tenure')),
                    'total_exp': safe_float(row.get('Total Exp')),
                    'resource_manager': safe_str(row.get('Resource Manager')),
                    'employment_type': safe_str(row.get('Employment Type')),
                    'department': safe_str(row.get('Department')),
                    'practice': safe_str(row.get('Practice')),
                    'technology': safe_str(row.get('Technology')),
                    'client': safe_str(row.get('Client')),
                    'project': safe_str(row.get('Project')),
                    'sub_project': safe_str(row.get('Sub-Project')),
                    'emp_billability': safe_str(row.get('EmpBillability', 'Bench')),
                    'start_date': safe_str(row.get('Start Date')),
                    'end_date': safe_str(row.get('End Date')),
                    'allocation_fte': safe_float(row.get('Allocation FTE')),
                    'billable_fte': safe_float(row.get('Billable FTE')),
                    'ctc': safe_float(row.get('CTC')),
                    'allocated_project_cost': safe_float(row.get('Allocated Project Cost')),
                    'allocation_status': safe_str(row.get('Allocation Status', 'Bench')),
                    'revenue': safe_float(row.get('Revenue')),
                    'probability_indicator': safe_float(row.get('Probability Indicator')),
                    'billability_weightage': safe_str(row.get('Billability Weightage %')),
                    'project_manager': safe_str(row.get('Project Manager')),
                    'project_type': safe_str(row.get('Project Type')),
                    'base_location': safe_str(row.get('Base Location')),
                    'designation': safe_str(row.get('Designation')),
                    'category': safe_str(row.get('Category')),
                    'exp_range': safe_str(row.get('Exp range')),
                    'band': safe_str(row.get('Band')),
                    'is_bench': is_bench,
                    'created_at': datetime.now(),
                    # ✅ FIX: Calculate and add monthly cost based on CTC
                    'monthly_cost': safe_float(row.get('CTC')) / 12 if safe_float(row.get('CTC')) > 0 else 0,
                }
                resources.append(resource)
            
            # Insert all resources
            if resources:
                resources_collection.insert_many(resources)
            
            return jsonify({
                'success': True,
                'message': f'{len(resources)} resources uploaded successfully',
                'count': len(resources)
            })
        else:
            return jsonify({'success': False, 'error': 'Invalid file format. Please upload Excel file.'}), 400
            
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/resources', methods=['GET'])
def get_resources():
    try:
        filter_type = request.args.get('type', 'all')
        
        query = {}
        if filter_type == 'bench':
            query = {'is_bench': True}
        elif filter_type == 'allocated':
            query = {'is_bench': False}
        
        resources_cursor = resources_collection.find(query)
        
        # ✅ FIX: Use a list comprehension for correct serialization
        serialized_resources = [serialize_doc(doc) for doc in resources_cursor]
            
        return jsonify({'success': True, 'resources': serialized_resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast', methods=['POST'])
def add_forecast():
    try:
        data = request.json
        
        selected_emp_ids = data.get('employee_ids', [])
        resources = list(resources_collection.find({'emp_id': {'$in': selected_emp_ids}}))
        
        # Use the stored monthly_cost for calculation
        monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        
        forecast = {
            'employee_ids': selected_emp_ids,
            'project_name': data.get('project_name', ''),
            'client_name': data.get('client_name', ''),
            'monthly_revenue': float(data.get('monthly_revenue', 0)),
            'start_date': data.get('start_date', ''),
            'end_date': data.get('end_date', ''),
            'duration_months': int(data.get('duration_months', 1)),
            'monthly_cost': monthly_cost,
            'total_revenue': float(data.get('monthly_revenue', 0)) * int(data.get('duration_months', 1)),
            'total_cost': monthly_cost * int(data.get('duration_months', 1)),
            'created_at': datetime.now()
        }
        
        forecast['profit_loss'] = forecast['total_revenue'] - forecast['total_cost']
        forecast['margin_percentage'] = ((forecast['total_revenue'] - forecast['total_cost']) / forecast['total_revenue'] * 100) if forecast['total_revenue'] > 0 else 0
        
        # Update resources - mark as allocated
        resources_collection.update_many(
            {'emp_id': {'$in': selected_emp_ids}},
            {'$set': {'is_bench': False, 'forecast_allocated': True}}
        )
        
        result = forecasts_collection.insert_one(forecast)
        forecast['_id'] = str(result.inserted_id)
        
        return jsonify({'success': True, 'forecast': forecast})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecasts', methods=['GET'])
def get_forecasts():
    try:
        forecasts_cursor = forecasts_collection.find()
        # ✅ FIX: Use a list comprehension for correct serialization
        serialized_forecasts = [serialize_doc(doc) for doc in forecasts_cursor]
        return jsonify({'success': True, 'forecasts': serialized_forecasts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/calculate-metrics', methods=['GET'])
def calculate_metrics():
    try:
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        
        total_resources = len(resources)
        bench_resources = [r for r in resources if r.get('is_bench', False)]
        allocated_resources = [r for r in resources if not r.get('is_bench', False)]
        
        # Use stored monthly_cost
        total_monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        bench_cost = sum(r.get('monthly_cost', 0) for r in bench_resources)
        allocated_cost = sum(r.get('monthly_cost', 0) for r in allocated_resources)
        
        current_date = datetime.now()
        active_revenue = 0
        for forecast in forecasts:
            start_date = parse_date(forecast.get('start_date'))
            end_date = parse_date(forecast.get('end_date'))
            if start_date and end_date and start_date <= current_date <= end_date:
                active_revenue += forecast.get('monthly_revenue', 0)
        
        existing_project_revenue = sum(r.get('revenue', 0) for r in allocated_resources if r.get('allocation_status') == 'Active')
        total_revenue = active_revenue + existing_project_revenue
        
        profit_loss = total_revenue - total_monthly_cost
        utilization = (len(allocated_resources) / total_resources * 100) if total_resources > 0 else 0
        
        next_month = current_date + timedelta(days=30)
        resources_exiting_next_month = []
        for resource in resources:
            end_date = parse_date(resource.get('end_date'))
            if end_date and current_date <= end_date <= next_month:
                resources_exiting_next_month.append(resource)
        
        metrics = {
            'total_resources': total_resources,
            'allocated_resources': len(allocated_resources),
            'bench_count': len(bench_resources),
            'total_monthly_cost': round(total_monthly_cost, 2),
            'allocated_cost': round(allocated_cost, 2),
            'bench_cost': round(bench_cost, 2),
            'total_revenue': round(total_revenue, 2),
            'profit_loss': round(profit_loss, 2),
            'margin_percentage': round((profit_loss / total_revenue * 100) if total_revenue > 0 else 0, 2),
            'utilization': round(utilization, 2),
            'status': 'Profit' if profit_loss >= 0 else 'Loss',
            'resources_exiting_next_month': len(resources_exiting_next_month),
            'exiting_cost': round(sum(r.get('monthly_cost', 0) for r in resources_exiting_next_month), 2)
        }
        
        return jsonify({'success': True, 'metrics': metrics})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast/<forecast_id>', methods=['DELETE'])
def delete_forecast(forecast_id):
    try:
        forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        if forecast:
            resources_collection.update_many(
                {'emp_id': {'$in': forecast.get('employee_ids', [])}},
                {'$set': {'is_bench': True, 'forecast_allocated': False}}
            )
            forecasts_collection.delete_one({'_id': ObjectId(forecast_id)})
            return jsonify({'success': True, 'message': 'Forecast deleted successfully'})
        else:
            return jsonify({'success': False, 'error': 'Forecast not found'}), 404
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/resources/exiting', methods=['GET'])
def get_exiting_resources():
    try:
        current_date = datetime.now()
        next_month = current_date + timedelta(days=30)
        
        all_resources_cursor = resources_collection.find()
        exiting_resources = []
        
        for doc in all_resources_cursor:
            end_date = parse_date(doc.get('end_date'))
            if end_date and current_date <= end_date <= next_month:
                # ✅ FIX: Serialize document before appending
                resource = serialize_doc(doc)
                resource['days_until_exit'] = (end_date - current_date).days
                exiting_resources.append(resource)
        
        exiting_resources.sort(key=lambda x: parser.parse(x.get('end_date', '')) if x.get('end_date') else datetime.max)
        
        return jsonify({'success': True, 'resources': exiting_resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)