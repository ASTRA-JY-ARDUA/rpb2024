from .config import brain_api_url

def construct_selection_expression(
    selection: str,
    instrument_type: str = 'EQUITY',
    region: str = 'USA',
    delay: int = 1,
    selection_limit: int = 1000,
    selection_handling: str = 'POSITIVE'):
    selection_data = {
        'settings.instrumentType': instrument_type,
        'settings.region': region,
        'settings.delay': delay,
        'selection': selection,
        'limit': 10,
        'selectionLimit': selection_limit,
        'selectionHandling': selection_handling
    }
    return selection_data

def run_selection(s, selection_data: dict):
    selection_response = s.get(
        brain_api_url + '/simulations/super-selection', params=selection_data
    )
    r = selection_response.json()
    selected_alphas_count = r.get('count')
    message = r.get('message', '')
    return {'selected_alphas_count': selected_alphas_count, 'message': message}
