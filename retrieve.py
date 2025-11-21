# 서버로부터 Dataset, Datafields, Operators, Alphas... 긁어오는 코드
from .config import DEFAULT_CONFIG, brain_api_url
from auth.session import get_s
import time
import pandas as pd
from helpful_functions import (
    expand_dict_columns, save_pnl, save_yearly_stats, get_alpha_pnl, get_alpha_yearly_stats
)
from typing import Any, Literal, Optional

from logger import logger

def get_my_alphas(s, limit=10, offset=0, order="-is.sharpe", status="ACTIVE", tag = "PowerPoolSelected", type = "REGULAR"):
    params = {
        "hidden": "false",
        "limit": limit,
        "offset": offset,
        "order": order,
        "status": status,
        "tag": tag,
        "type": type
    }

    url = "https://api.worldquantbrain.com/users/self/alphas"
    resp = s.get(url, params=params)
    return resp.json()

def submitted_alpha_infos(s, status="ACTIVE"):
   submitted_alphas = []
   is_100 = 100
   iterations = 0
   while(is_100 == 100):
       submitted_alphas_part = get_my_alphas(s, limit = 100, offset = iterations*100, order = "-is.sharpe", status = status)
       submitted_alphas += submitted_alphas_part["results"]
       
       is_100 = len(submitted_alphas_part["results"])
       iterations += 1
       
   return submitted_alphas


# def get_datasets(    
#     instrument_type: str = 'EQUITY',
#     region: str = 'USA',
#     delay: int = 1,
#     universe: str = 'TOP3000'
# ):
#     s = get_s(refresh_mode='stop')
#     url = brain_api_url + "/data-sets?" +\
#         f"instrumentType={instrument_type}&region={region}&delay={str(delay)}&universe={universe}"
#     result = s.get(url)
#     datasets_df = pd.DataFrame(result.json()['results'])
#     return datasets_df



# def get_datafields(    
#     instrument_type: str = 'EQUITY',
#     region: str = 'USA',
#     delay: int = 1,
#     universe: str = 'TOP3000',
#     dataset_id: str = '',
#     search: str = ''
# ):
#     s = get_s(refresh_mode='stop')
#     if len(search) == 0:
#         url_template = brain_api_url + "/data-fields?" +\
#             f"&instrumentType={instrument_type}" +\
#             f"&region={region}&delay={str(delay)}&universe={universe}&dataset.id={dataset_id}&limit=50" +\
#             "&offset={x}"
#         count = s.get(url_template.format(x=0)).json()['count'] 
#     else:
#         url_template = brain_api_url + "/data-fields?" +\
#             f"&instrumentType={instrument_type}" +\
#             f"&region={region}&delay={str(delay)}&universe={universe}&limit=50" +\
#             f"&search={search}" +\
#             "&offset={x}"
#         count = 100
    
#     max_try=5
#     datafields_list = []
#     for x in range(0, count, 50):
#         for _ in range(max_try):
#             datafields = s.get(url_template.format(x=x))
#             if 'results' in datafields.json():
#                 break
#             else:
#                 time.sleep(5)
            
#         datafields_list.append(datafields.json()['results'])

#     datafields_list_flat = [item for sublist in datafields_list for item in sublist]

#     datafields_df = pd.DataFrame(datafields_list_flat)
#     return datafields_df


def get_datasets(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    delay: int = 1,
    universe: str = "TOP3000",
    theme: str = "false",
) -> pd.DataFrame:
    """
    Retrieve available datasets based on specified parameters.

    Args:
        s (SingleSession): An authenticated session object.
        instrument_type (str, optional): The type of instrument. Defaults to "EQUITY".
        region (str, optional): The region. Defaults to "USA".
        delay (int, optional): The delay. Defaults to 1.
        universe (str, optional): The universe. Defaults to "TOP3000".
        theme (str, optional): The theme. Defaults to "false".

    Returns:
        pandas.DataFrame: A DataFrame containing information about available datasets.
    """
    s = get_s(refresh_mode='stop')
    url = (
        brain_api_url
        + "/data-sets?"
        + f"instrumentType={instrument_type}&region={region}&delay={str(delay)}&universe={universe}&theme={theme}"
    )
    result = s.get(url)
    datasets_df = pd.DataFrame(result.json()["results"])
    datasets_df = expand_dict_columns(datasets_df)
    return datasets_df


def get_datafields(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    delay: int = 1,
    universe: str = "TOP3000",
    theme: str = "false",
    dataset_id: str = "",
    data_type: str = "MATRIX",
    search: str = "",
) -> pd.DataFrame:
    """
    Retrieve available datafields based on specified parameters.

    Args:
        s (SingleSession): An authenticated session object.
        instrument_type (str, optional): The type of instrument. Defaults to "EQUITY".
        region (str, optional): The region. Defaults to "USA".
        delay (int, optional): The delay. Defaults to 1.
        universe (str, optional): The universe. Defaults to "TOP3000".
        theme (str, optional): The theme. Defaults to "false".
        dataset_id (str, optional): The ID of a specific dataset. Defaults to "".
        data_type (str, optional): The type of data. Defaults to "MATRIX".
        search (str, optional): A search string to filter datafields. Defaults to "".

    Returns:
        pandas.DataFrame: A DataFrame containing information about available datafields.
    """
    s = get_s(refresh_mode='stop')
    type_param = f"&type={data_type}" if data_type != "ALL" else ""
    if len(search) == 0:
        url_template = (
            brain_api_url
            + "/data-fields?"
            + f"&instrumentType={instrument_type}"
            + f"&region={region}&delay={str(delay)}&universe={universe}{type_param}&dataset.id={dataset_id}&limit=50"
            + "&offset={x}"
        )
        count = s.get(url_template.format(x=0)).json()["count"]
        if count == 0:
            logger.warning(
                f"No fields found: region={region}, delay={str(delay)}, universe={universe}, "
                f"type={data_type}, dataset.id={dataset_id}"
            )
            return pd.DataFrame()

    else:
        url_template = (
            brain_api_url
            + "/data-fields?"
            + f"&instrumentType={instrument_type}"
            + f"&region={region}&delay={str(delay)}&universe={universe}{type_param}&limit=50"
            + f"&search={search}"
            + "&offset={x}"
        )
        count = 100

    max_try = 5
    datafields_list = []
    for x in range(0, count, 50):
        for _ in range(max_try):
            datafields = s.get(url_template.format(x=x))
            if "results" in datafields.json():
                break
            time.sleep(5)

        datafields_list.append(datafields.json()["results"])

    datafields_list_flat = [item for sublist in datafields_list for item in sublist]

    datafields_df = pd.DataFrame(datafields_list_flat)
    datafields_df = expand_dict_columns(datafields_df)
    return datafields_df


def get_operators() -> pd.DataFrame:
    """
    Fetches and processes the list of operators from the WorldQuant Brain API.

    This function retrieves the operators from the provided session `s`,
    explodes the 'scope' column (which contains lists) into separate rows,
    and returns the resulting DataFrame.

    Args:
    s (SingleSession): An authenticated session object.

    Returns:
    pd.DataFrame: A DataFrame containing the operators with each scope entry
    as a separate row.
    """
    s = get_s(refresh_mode='stop')
    df = pd.DataFrame(s.get(brain_api_url + "/operators").json())
    return df.explode('scope').reset_index(drop=True)


def get_simulation_result_json(alpha_id: str):
    s = get_s(refresh_mode='stop')
    return s.get(brain_api_url + "/alphas/" + alpha_id).json()

def get_specified_alpha_stats(
    s,
    alpha_id,
    simulate_data,
    get_pnl: bool = False,
    get_stats: bool = False,
    save_pnl_file: bool = False,
    save_stats_file: bool = False,
    save_result_file: bool = False,
    check_submission: bool = False,
    check_self_corr: bool = False,
    check_prod_corr: bool = False,
):
    """
    (기존 stats.py 그대로; 내부에서 필요한 것만 지연 import 해서 순환 방지)
    """
    pnl = None
    stats = None

    if alpha_id is None:
        return {
            'alpha_id': None, 'simulate_data': simulate_data, 'is_stats': None,
            'pnl': pnl, 'stats': stats, 'is_tests': None, 'train': None, 'test': None
        }

    result = get_simulation_result_json(s, alpha_id)
    region = result["settings"]["region"]
    train = result["train"]
    test = result["test"]
    is_stats = pd.DataFrame(
        [{key: value for key, value in result['is'].items() if key != 'checks'}]
    ).assign(alpha_id=alpha_id)

    if get_pnl:
        pnl = get_alpha_pnl(s, alpha_id)
    if get_stats:
        stats = get_alpha_yearly_stats(s, alpha_id)

    # if save_result_file:
    #     # 원본 코드 유지 (정의가 외부에 있다고 가정)
    #     save_simulation_result(result)  # noqa: F821
    if save_pnl_file and get_pnl:
        save_pnl(pnl, alpha_id, region)
    if save_stats_file and get_stats:
        save_yearly_stats(stats, alpha_id, region)

    is_tests = pd.DataFrame(result["is"]["checks"]).assign(alpha_id=alpha_id)

    if check_submission:
        # 순환 방지 위해 지연 import
        from .submission import get_check_submission
        is_tests = get_check_submission(s, alpha_id)
        return {
            'alpha_id': alpha_id, 'simulate_data': simulate_data, 'is_stats': is_stats,
            'pnl': pnl, 'stats': stats, 'is_tests': is_tests, 'train': train, 'test': test
        }

    if check_self_corr and not check_submission:        
        self_corr_test = check_self_corr_test(s, alpha_id)
        is_tests = (
            is_tests.append(self_corr_test, ignore_index=True, sort=False)
            .drop_duplicates(subset=["test"], keep="last")
            .reset_index(drop=True)
        )

    if check_prod_corr and not check_submission:        
        prod_corr_test = check_prod_corr_test(s, alpha_id)
        is_tests = (
            is_tests.append(prod_corr_test, ignore_index=True, sort=False)
            .drop_duplicates(subset=["test"], keep="last")
            .reset_index(drop=True)
        )

    return {
        'alpha_id': alpha_id, 'simulate_data': simulate_data, 'is_stats': is_stats,
        'pnl': pnl, 'stats': stats, 'is_tests': is_tests, 'train': train, 'test': test
    }

def get_result_from_id(alpha_id):
    s = get_s(refresh_mode='stop')
    raw_result = get_simulation_result_json(alpha_id)
    result = {
        "alpha_id": raw_result["id"],
        "simulate_data": {
            "type": raw_result["type"],
            "settings": raw_result["settings"],
            "regular": raw_result["regular"]["code"]
        }
    }
    return get_specified_alpha_stats(s, result['alpha_id'], result['simulate_data'], **DEFAULT_CONFIG)

def get_results_from_id(alpha_id_list):
    return [get_result_from_id(i) for i in alpha_id_list]

def set_alpha_properties(    
    alpha_id: str,
    name: Optional[str] = None,
    color: Optional[str] = None,
    regular_desc: Optional[str] = None,
    selection_desc: str = "None",
    combo_desc: str = "None",
    tags: list[str] = ["ace_tag"]
):
    """
    Update the properties of an alpha.

    Args:
        s (SingleSession): An authenticated session object.
        alpha_id (str): The ID of the alpha to update.
        name (str, optional): The new name for the alpha. Defaults to None.
        color (str, optional): The new color for the alpha. Defaults to None.
        regular_desc (str, optional): Description for regular alpha. Defaults to None.
        selection_desc (str, optional): Description for the selection part of a super alpha. Defaults to "None".
        combo_desc (str, optional): Description for the combo part of a super alpha. Defaults to "None".
        tags (list, optional): List of tags to apply to the alpha. Defaults to ["ace_tag"].

    Returns:
        requests.Response: The response object from the API call.
    """
    s = get_s()
    params = {
        "color": color,
        "name": name,
        "tags": tags,
        "category": None,
        "regular": {"description": regular_desc},
        "combo": {"description": combo_desc},
        "selection": {"description": selection_desc},
    }
    response = s.patch(brain_api_url + "/alphas/" + alpha_id, json=params)

    return response


#------------------corr check 관련 함수들------------------------



def get_prod_corr(alpha_id):
    s = get_s(refresh_mode='stop')
    while True:
        result = s.get(brain_api_url + "/alphas/" + alpha_id + "/correlations/prod")
        if "retry-after" in result.headers:
            time.sleep(float(result.headers["Retry-After"]))
        else:
            break
    if result.json().get("records", 0) == 0:
        return pd.DataFrame()
    columns = [dct["name"] for dct in result.json()["schema"]["properties"]]
    prod_corr_df = pd.DataFrame(result.json()["records"], columns=columns).assign(alpha_id=alpha_id)
    return prod_corr_df

def check_prod_corr_test(alpha_id, threshold: float = 0.7):
    prod_corr_df = get_prod_corr(alpha_id)
    value = prod_corr_df[prod_corr_df.alphas > 0]["max"].max()
    result = [{"test": "PROD_CORRELATION", "result": "PASS" if value <= threshold else "FAIL",
               "limit": threshold, "value": value, "alpha_id": alpha_id}]
    return pd.DataFrame(result)

def get_self_corr(alpha_id):
    s = get_s(refresh_mode='stop')
    while True:
        result = s.get(brain_api_url + "/alphas/" + alpha_id + "/correlations/self")
        if "retry-after" in result.headers:
            time.sleep(float(result.headers["Retry-After"]))
        else:
            break
    if result.json().get("records", 0) == 0:
        return pd.DataFrame()
    records_len = len(result.json()["records"])
    if records_len == 0:
        return pd.DataFrame()
    columns = [dct["name"] for dct in result.json()["schema"]["properties"]]
    self_corr_df = pd.DataFrame(result.json()["records"], columns=columns).assign(alpha_id=alpha_id)
    return self_corr_df

def check_self_corr_test(alpha_id, threshold: float = 0.7):
    self_corr_df = get_self_corr(alpha_id)
    if self_corr_df.empty:
        result = [{"test": "SELF_CORRELATION", "result": "PASS", "limit": threshold, "value": 0, "alpha_id": alpha_id}]
    else:
        value = self_corr_df["correlation"].max()
        result = [{"test": "SELF_CORRELATION", "result": "PASS" if value < threshold else "FAIL",
                   "limit": threshold, "value": value, "alpha_id": alpha_id}]
    return pd.DataFrame(result)

def get_power_pool_corr(alpha_id):
    s = get_s(refresh_mode='stop')
    while True:
        result = s.get(brain_api_url + "/alphas/" + alpha_id + "/correlations/power-pool")
        if "retry-after" in result.headers:
            time.sleep(float(result.headers["Retry-After"]))
        else:
            break
    if result.json().get("records", 0) == 0:
        return pd.DataFrame()
    columns = [dct["name"] for dct in result.json()["schema"]["properties"]]
    prod_corr_df = pd.DataFrame(result.json()["records"], columns=columns).assign(alpha_id=alpha_id)
    return prod_corr_df

def check_power_pool_test(alpha_id, threshold: float = 0.5):
    prod_corr_df = get_power_pool_corr()  # 원본의 미사용 변수/오타는 유지
    value = prod_corr_df[prod_corr_df.alphas > 0]["max"].max()  # 원본 그대로
    result = [{"test": "POWER-POOL_CORRELATION", "result": "PASS" if value <= threshold else "FAIL",
               "limit": threshold, "value": value, "alpha_id": alpha_id}]
    return pd.DataFrame(result)