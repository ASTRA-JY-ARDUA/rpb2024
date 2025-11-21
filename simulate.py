# ace_lib/simulate.py
from typing import Literal
import time
import numpy as np
from multiprocessing.pool import ThreadPool
from functools import partial
import tqdm

from .config import brain_api_url
from auth.session import get_s, session, RefreshMode 

from .retrieve import get_simulation_result_json, set_alpha_properties
#from helpful_functions import save_pnl, save_yearly_stats, get_alpha_pnl, get_alpha_yearly_stats
from telegram.api import send_telegram_message

def generate_alpha(
    regular: str = None,
    selection: str = None,
    combo: str = None,
    alpha_type: Literal["REGULAR", "SUPER"] = "REGULAR",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    decay: int = 0,
    neutralization: str = "INDUSTRY",
    truncation: float = 0.08,
    pasteurization: str = "ON",
    test_period: str = "P0Y0M0D",
    unit_handling: str = "VERIFY",
    nan_handling: str = "OFF",
    selection_handling: str = "POSITIVE",
    selection_limit: int = 100,
    visualization: bool = False,
    maxTrade = 'OFF'
):
    if (isinstance(test_period, float) and np.isnan(test_period)):
        test_period = "P0Y0M0D"

    settings = {
        "instrumentType": "EQUITY",
        "region": region,
        "universe": universe,
        "delay": delay,
        "decay": decay,
        "neutralization": neutralization,
        "truncation": truncation,
        "pasteurization": pasteurization,
        "testPeriod": test_period,
        "unitHandling": unit_handling,
        "nanHandling": nan_handling,
        "language": "FASTEXPR",
        "visualization": visualization,
        "maxTrade" : maxTrade
    }
    if alpha_type == "REGULAR":
        simulation_data = {"type": alpha_type, "settings": settings, "regular": regular}
    elif alpha_type == "SUPER":
        simulation_data = {
            "type": alpha_type,
            "settings": {**settings, "selectionHandling": selection_handling, "selectionLimit": selection_limit},
            "combo": combo,
            "selection": selection
        }
    else:
        print('ERROR: alpha_type should be REGULAR or SUPER')
        return {}
    return simulation_data

def start_simulation(s, simulate_data):
    return s.post(brain_api_url + "/simulations", json=simulate_data)

def simulation_progress(s, simulate_response):
    if simulate_response.status_code // 100 != 2:
        print(simulate_response.text)
        return {"completed": False, "result": {}}

    simulation_progress_url = simulate_response.headers["Location"]
    error_flag = False
    while True:
        simulation_progress = s.get(simulation_progress_url)
        if simulation_progress.headers.get("Retry-After", 0) == 0:
            if simulation_progress.json().get("status", "ERROR") == "ERROR":
                error_flag = True
            break
        time.sleep(float(simulation_progress.headers["Retry-After"]))

    if error_flag:
        try:
            err = simulation_progress.json()
        except Exception:
            err = None
        printed = False
        if isinstance(err, dict):
            for k in ("message", "error", "detail", "errors", "code", "status", "reason", "type", "traceId"):
                if k in err and err[k]:
                    print(f"{k}: {err if k!='message' else err[k]}")
                    printed = True
        if not printed:
            body = (simulation_progress.text or "").strip()
            if body:
                print(body)
            else:
                print(f"HTTP {simulation_progress.status_code}")
        return {"completed": False, "result": {}}

    alpha = simulation_progress.json().get("alpha", 0)
    if alpha == 0:
        return {"completed": False, "result": {}}
    simulation_result = get_simulation_result_json(alpha)
    return {"completed": True, "result": simulation_result}

def multisimulation_progress(s, simulate_response):
    if simulate_response.status_code // 100 != 2:
        print(simulate_response.text)
        return {"completed": False, "result": {}}

    simulation_progress_url = simulate_response.headers["Location"]
    error_flag = False
    while True:
        simulation_progress = s.get(simulation_progress_url)
        if simulation_progress.headers.get("Retry-After", 0) == 0:
            if simulation_progress.json().get("status", "ERROR") == "ERROR":
                error_flag = True
            break
        time.sleep(float(simulation_progress.headers["Retry-After"]))

    if error_flag:
        try:
            err = simulation_progress.json()
        except Exception:
            err = None
        printed = False
        if isinstance(err, dict):
            for k in ("message", "error", "detail", "errors", "code", "status", "reason", "type", "traceId"):
                if k in err and err[k]:
                    print(f"{k}: {err}")
                    printed = True
        if not printed:
            body = (simulation_progress.text or "").strip()
            if body:
                print(body)
            else:
                print(f"HTTP {simulation_progress.status_code}")
        return {"completed": False, "result": {}}

    children = simulation_progress.json().get("children", 0)
    if len(children) == 0:
        return {"completed": False, "result": {}}
    children_list = []
    for child in children:
        child_progress = s.get(brain_api_url + "/simulations/" + child)
        alpha = child_progress.json()["alpha"]
        child_result = get_simulation_result_json(alpha)
        children_list.append(child_result)
    return {"completed": True, "result": children_list}

def simulate_single_alpha(s, simulate_data):
    s = get_s(refresh_mode='message')

    simulate_response = start_simulation(s, simulate_data)
    simulation_result = simulation_progress(s, simulate_response)
    if not simulation_result["completed"]:
        return None
    result = simulation_result["result"]
    set_alpha_properties(result["id"])
    return result

def simulate_multi_alpha(s, simulate_data_list):
    s = get_s(refresh_mode='message')

    if len(simulate_data_list) == 1:
        result = simulate_single_alpha(s, simulate_data_list[0])
        return [result] if result is not None else []

    simulate_response = start_simulation(s, simulate_data_list)
    simulation_result = multisimulation_progress(s, simulate_response)
    if not simulation_result["completed"]:
        return []
    result_list = simulation_result["result"]
    for x in result_list:
        set_alpha_properties(x["id"])
    return result_list

def simulate_alpha_list(alpha_list, limit_of_concurrent_simulations=3):
    s = get_s(refresh_mode='message')
    result_list = []
    with ThreadPool(limit_of_concurrent_simulations) as pool:
        with tqdm.tqdm(total=len(alpha_list)) as pbar:
            for result in pool.imap_unordered(partial(simulate_single_alpha, s), alpha_list):
                if result is not None:
                    result_list.append(result)
                pbar.update()
    return result_list


def simulate_alpha_list_multi(
    alpha_list,
    limit_of_concurrent_simulations=7,
    limit_of_multi_simulations=10,
    max_retries=3,
    retry_delay=60,
):

    s = get_s(refresh_mode='message')
    print([i['regular'] for i in alpha_list])

    if not (2 <= limit_of_multi_simulations <= 10):
        print('Warning, limit of multi-simulation should be 2..10')
        limit_of_multi_simulations = 3

    if len(alpha_list) < 10:
        print('Warning, list of alphas too short, using single simulation')
        return simulate_alpha_list(alpha_list, limit_of_concurrent_simulations)

    if any(d['type'] == 'SUPER' for d in alpha_list):
        print('Warning, multisimulation is not supported for SuperAlphas')
        return simulate_alpha_list(alpha_list, limit_of_concurrent_simulations)

    tasks = [alpha_list[i:i + limit_of_multi_simulations] for i in range(0, len(alpha_list), limit_of_multi_simulations)]
    result_list = []

    def execute_with_retry(task):
        for attempt in range(max_retries):
            try:
                s = get_s(refresh_mode='message') 
                return simulate_multi_alpha(s, task)
            except Exception as e:
                if attempt == max_retries - 1:
                    print(f"Failed after {max_retries} attempts: {str(e)}")
                    return -2
                print(f"Attempt {attempt + 1} failed: {str(e)}")
                time.sleep(retry_delay)

    with ThreadPool(limit_of_concurrent_simulations) as pool:
        with tqdm.tqdm(total=len(tasks)) as pbar:
            for result in pool.imap_unordered(execute_with_retry, tasks):
                if result == -1:
                    print("Terminating due to authentication failure.")
                    send_telegram_message('authentication expired')
                    pool.terminate()
                    return None
                elif result == -2:
                    print("Terminating due to critical error.")
                    send_telegram_message('error occurred')
                    pool.terminate()
                    return -1
                result_list.append(result)
                pbar.update()

    result_list_flat = [item for sublist in result_list for item in sublist]
    return result_list_flat

