def screen(transaction,request,context):
    rules=[(context['material_matches']==3,'产区品种或工艺有差异'),(context['grade_gap']<=1,'等级不可比'),
           (context['relative_size_gap']<=.45,'成交规模不可比'),(0<=transaction['age']<request['lookback'],'成交不在回溯窗'),
           (transaction['sold'] and transaction['hammer']>0,'无真实落槌金额'),(not transaction['affiliated'],'关联买方')]
    return [label for passes,label in rules if not passes]


def collection_requirements(transaction, comparable_profile, context):
    return {'remaining_lookback_days':comparable_profile['lookback']-transaction['age'],
            'independent_trade':not transaction['affiliated'],'recorded_process':transaction['process'],
            'valid_trade_price':transaction['hammer'] if transaction['sold'] else None,'registered_net_grams':transaction['grams']}
