def _delete_duplicates_from_result(result):
    alpha_id_lst = []
    result_new = []
    for x in result:
        if x['alpha_id'] is not None:
            if x['alpha_id'] not in alpha_id_lst:
                result_new.append(x)
                alpha_id_lst.append(x['alpha_id'])
        else:
            result_new.append(x)
    return result_new
