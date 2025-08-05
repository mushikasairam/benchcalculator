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

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/upload-resources', methods=['POST'])
def upload_resources():
    try:
        file = request.files['file']
        if file.filename.endswith('.xlsx') or file.filename.endswith('.xls'):
            # Read Excel file
            df = pd.read_excel(file)
            
            # Clear existing resources
            resources_collection.delete_many({})
            
            # Process and insert resources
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
                    'pid': str(row.get('PID', '')),
                    'client_id': str(row.get('Client ID', '')),
                    'emp_id': str(row.get('EMP ID', '')),
                    'associate_name': str(row.get('Associate Name', '')),
                    'hire_date': str(row.get('Hire Date', '')),
                    'exp_at_hire': float(row.get('Exp @ Hire (in yrs)', 0)) if pd.notna(row.get('Exp @ Hire (in yrs)')) else 0,
                    'relevant_exp': float(row.get('Relevant Exp', 0)) if pd.notna(row.get('Relevant Exp')) else 0,
                    'prowess_tenure': float(row.get('Prowess Tenure', 0)) if pd.notna(row.get('Prowess Tenure')) else 0,
                    'total_exp': float(row.get('Total Exp', 0)) if pd.notna(row.get('Total Exp')) else 0,
                    'resource_manager': str(row.get('Resource Manager', '')),
                    'employment_type': str(row.get('Employment Type', '')),
                    'department': str(row.get('Department', '')),
                    'practice': str(row.get('Practice', '')),
                    'technology': str(row.get('Technology', '')),
                    'client': str(row.get('Client', '')),
                    'project': str(row.get('Project', '')),
                    'sub_project': str(row.get('Sub-Project', '')),
                    'emp_billability': str(row.get('EmpBillability', 'Bench')),
                    'start_date': str(row.get('Start Date', '')),
                    'end_date': str(row.get('End Date', '')),
                    'allocation_fte': float(row.get('Allocation FTE', 0)) if pd.notna(row.get('Allocation FTE')) else 0,
                    'billable_fte': float(row.get('Billable FTE', 0)) if pd.notna(row.get('Billable FTE')) else 0,
                    'ctc': float(row.get('CTC', 0)) if pd.notna(row.get('CTC')) else 0,
                    'allocated_project_cost': float(row.get('Allocated Project Cost', 0)) if pd.notna(row.get('Allocated Project Cost')) else 0,
                    'allocation_status': str(row.get('Allocation Status', 'Bench')),
                    'revenue': float(row.get('Revenue', 0)) if pd.notna(row.get('Revenue')) else 0,
                    'probability_indicator': float(row.get('Probability Indicator', 0)) if pd.notna(row.get('Probability Indicator')) else 0,
                    'billability_weightage': str(row.get('Billability Weightage %', '')),
                    'project_manager': str(row.get('Project Manager', '')),
                    'project_type': str(row.get('Project Type', '')),
                    'base_location': str(row.get('Base Location', '')),
                    'designation': str(row.get('Designation', '')),
                    'category': str(row.get('Category', '')),
                    'exp_range': str(row.get('Exp range', '')),
                    'band': str(row.get('Band', '')),
                    'is_bench': is_bench,
                    'created_at': datetime.now()
                }
                resources.append(resource)
            
            # Insert all resources
            result = resources_collection.insert_many(resources)
            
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
        
        if filter_type == 'bench':
            resources = list(resources_collection.find({'is_bench': True}))
        elif filter_type == 'allocated':
            resources = list(resources_collection.find({'is_bench': False}))
        else:
            resources = list(resources_collection.find())
            
        for resource in resources:
            resource = serialize_doc(resource)
        return jsonify({'success': True, 'resources': resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast', methods=['POST'])
def add_forecast():
    try:
        data = request.json
        
        # Get selected resources to calculate cost
        selected_emp_ids = data.get('employee_ids', [])
        resources = list(resources_collection.find({'emp_id': {'$in': selected_emp_ids}}))
        
        # Calculate monthly cost for selected resources
        monthly_cost = sum(r.get('ctc', 0) / 12 for r in resources)  # CTC is annual, convert to monthly
        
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
        
        # Calculate profit/loss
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
        forecasts = list(forecasts_collection.find())
        for forecast in forecasts:
            forecast = serialize_doc(forecast)
        return jsonify({'success': True, 'forecasts': forecasts})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/calculate-metrics', methods=['GET'])
def calculate_metrics():
    try:
        # Get all resources and forecasts
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        
        # Current month calculations
        total_resources = len(resources)
        bench_resources = [r for r in resources if r.get('is_bench', False)]
        allocated_resources = [r for r in resources if not r.get('is_bench', False)]
        
        # Calculate costs (monthly)
        total_monthly_cost = sum(r.get('ctc', 0) / 12 for r in resources)
        bench_cost = sum(r.get('ctc', 0) / 12 for r in bench_resources)
        allocated_cost = sum(r.get('ctc', 0) / 12 for r in allocated_resources)
        
        # Calculate revenue from active projects (current month)
        current_date = datetime.now()
        active_revenue = 0
        
        for forecast in forecasts:
            start_date = parse_date(forecast.get('start_date'))
            end_date = parse_date(forecast.get('end_date'))
            
            if start_date and end_date:
                if start_date <= current_date <= end_date:
                    active_revenue += forecast.get('monthly_revenue', 0)
        
        # Add existing project revenue
        existing_project_revenue = sum(r.get('revenue', 0) for r in allocated_resources if r.get('allocation_status') == 'Active')
        total_revenue = active_revenue + existing_project_revenue
        
        # Calculate metrics
        profit_loss = total_revenue - total_monthly_cost
        utilization = (len(allocated_resources) / total_resources * 100) if total_resources > 0 else 0
        
        # Forecast next month (resources going to bench)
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
            'exiting_cost': round(sum(r.get('ctc', 0) / 12 for r in resources_exiting_next_month), 2)
        }
        
        return jsonify({'success': True, 'metrics': metrics})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

@app.route('/api/forecast/<forecast_id>', methods=['DELETE'])
def delete_forecast(forecast_id):
    try:
        # Get the forecast to find employee IDs
        forecast = forecasts_collection.find_one({'_id': ObjectId(forecast_id)})
        if forecast:
            # Mark employees as bench again
            resources_collection.update_many(
                {'emp_id': {'$in': forecast.get('employee_ids', [])}},
                {'$set': {'is_bench': True, 'forecast_allocated': False}}
            )
            
            # Delete the forecast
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
        
        all_resources = list(resources_collection.find())
        exiting_resources = []
        
        for resource in all_resources:
            end_date = parse_date(resource.get('end_date'))
            if end_date and current_date <= end_date <= next_month:
                resource = serialize_doc(resource)
                resource['days_until_exit'] = (end_date - current_date).days
                exiting_resources.append(resource)
        
        # Sort by exit date
        exiting_resources.sort(key=lambda x: x.get('end_date', ''))
        
        return jsonify({'success': True, 'resources': exiting_resources})
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    app.run(debug=True, port=5000)