from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from pymongo import MongoClient
from datetime import datetime, timedelta
import pandas as pd
from bson import ObjectId
from dateutil import parser
import os

app = Flask(__name__, static_folder='static', template_folder='templates')
CORS(app)

# MongoDB connection
client = MongoClient('mongodb://localhost:27017/')
db = client['bench_calculator']
resources_collection = db['resources']
forecasts_collection = db['forecasts']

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
def get_resources():
    try:
        resources_cursor = resources_collection.find()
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
def get_monthly_metrics():
    try:
        resources = list(resources_collection.find())
        forecasts = list(forecasts_collection.find())
        total_monthly_cost = sum(r.get('monthly_cost', 0) for r in resources)
        
        # Debug: Print forecasts structure
        print(f"\nTotal forecasts found: {len(forecasts)}")
        for f in forecasts:
            print(f"Forecast: {f.get('project_name')} - Monthly Revenue: {f.get('monthly_revenue')}")
        
        # Generate data for Aug to March (8 months)
        monthly_data = []
        current_date = datetime.now()
        
        # Always show Aug 2024 to March 2025 for now
        months_to_show = [
            (2024, 8),      # August 2024
            (2024, 9),      # September 2024
            (2024, 10),     # October 2024
            (2024, 11),     # November 2024
            (2024, 12),     # December 2024
            (2025, 1),      # January 2025
            (2025, 2),      # February 2025
            (2025, 3)       # March 2025
        ]
        
        for year, month in months_to_show:
            month_start = datetime(year, month, 1)
            # Get last day of month
            if month == 12:
                month_end = datetime(year + 1, 1, 1) - timedelta(days=1)
            else:
                month_end = datetime(year, month + 1, 1) - timedelta(days=1)
            
            # Calculate revenue for this month from all forecasts
            month_revenue = 0
            
            print(f"\nCalculating for {month_start.strftime('%b %Y')}")
            
            for forecast in forecasts:
                forecast_name = forecast.get('project_name', 'Unknown')
                print(f"  Checking forecast: {forecast_name}")
                
                for allocation in forecast.get('resource_allocations', []):
                    # Get dates as strings first
                    start_date_str = allocation.get('start_date', '')
                    end_date_str = allocation.get('end_date', '')
                    
                    print(f"    Resource: {allocation.get('associate_name')} - Start: {start_date_str}, End: {end_date_str}")
                    
                    # Parse dates
                    start_date = None
                    end_date = None
                    
                    if start_date_str:
                        try:
                            # Try parsing as ISO format first
                            if 'T' in start_date_str:
                                start_date = datetime.fromisoformat(start_date_str.split('T')[0])
                            else:
                                start_date = datetime.strptime(start_date_str, '%Y-%m-%d')
                        except:
                            try:
                                start_date = parse_date(start_date_str)
                            except:
                                print(f"      Failed to parse start date: {start_date_str}")
                                continue
                    
                    if end_date_str:
                        try:
                            # Try parsing as ISO format first
                            if 'T' in end_date_str:
                                end_date = datetime.fromisoformat(end_date_str.split('T')[0])
                            else:
                                end_date = datetime.strptime(end_date_str, '%Y-%m-%d')
                        except:
                            try:
                                end_date = parse_date(end_date_str)
                            except:
                                print(f"      Failed to parse end date: {end_date_str}")
                                continue
                    
                    if start_date and end_date:
                        print(f"      Parsed dates - Start: {start_date}, End: {end_date}")
                        # Check if allocation is active in this month
                        if start_date <= month_end and end_date >= month_start:
                            monthly_rev = allocation.get('monthly_revenue', 0)
                            month_revenue += monthly_rev
                            print(f"      ✓ Active in {month_start.strftime('%b %Y')} - Revenue: {monthly_rev}")
                        else:
                            print(f"      ✗ Not active in {month_start.strftime('%b %Y')}")
            
            # For now, let's use the total monthly revenue from all forecasts if we're within any forecast period
            # This is a simpler approach that should show the revenue
            if month_revenue == 0 and forecasts:
                # Check if any forecast is active during this month
                for forecast in forecasts:
                    for allocation in forecast.get('resource_allocations', []):
                        start_date_str = allocation.get('start_date', '')
                        end_date_str = allocation.get('end_date', '')
                        
                        if start_date_str and end_date_str:
                            try:
                                start_date = datetime.strptime(start_date_str.split('T')[0] if 'T' in start_date_str else start_date_str, '%Y-%m-%d')
                                end_date = datetime.strptime(end_date_str.split('T')[0] if 'T' in end_date_str else end_date_str, '%Y-%m-%d')
                                
                                if start_date <= month_end and end_date >= month_start:
                                    # Use the forecast's total monthly revenue
                                    month_revenue = forecast.get('monthly_revenue', 0)
                                    break
                            except:
                                pass
                    if month_revenue > 0:
                        break
            
            print(f"  Total Revenue for {month_start.strftime('%b %Y')}: {month_revenue}")
            
            monthly_data.append({
                'month': month_start.strftime('%b %Y'),
                'revenue': round(month_revenue, 2),
                'cost': round(total_monthly_cost, 2),
                'profit_loss': round(month_revenue - total_monthly_cost, 2)
            })
        
        print(f"\nFinal monthly data: {monthly_data}")
        return jsonify({'success': True, 'monthly_data': monthly_data})
    except Exception as e:
        print(f"Error in monthly metrics: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)}), 500

if __name__ == '__main__':
    if not os.path.exists('templates'):
        os.makedirs('templates')
    if not os.path.exists('templates/index.html'):
        with open('templates/index.html', 'w') as f:
            f.write('<html><body>Loading application...</body></html>')
    app.run(debug=True, port=5000)