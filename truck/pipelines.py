from truck.config import COLECCION_MANT

PIPE_GARANTIAS = [
    {"$group": {"_id": "$finanzas.garantia_aplicada", "cantidad": {"$sum": 1}}},
    {"$project": {"_id": 0, "Tipo_Garantia": "$_id", "Cantidad_Arriendos": "$cantidad"}},
]

PIPE_RENTABILIDAD = [  # una multa condonada no se cobra: no suma
    {"$addFields": {"cobrables": {"$filter": {"input": "$multas", "as": "m",
                                              "cond": {"$ne": ["$$m.estado", "CONDONADA"]}}}}},
    {"$addFields": {"total_multas": {"$sum": "$cobrables.monto"}}},
    {"$addFields": {"ingreso_total": {"$add": ["$finanzas.total_arriendo", "$total_multas"]}}},
    {"$group": {"_id": "$camion.patente", "Ingreso_Total": {"$sum": "$ingreso_total"}}},
    {"$sort": {"Ingreso_Total": -1}},
]

PIPE_TIPO_CLIENTE = [
    {"$group": {"_id": "$cliente.tipo_cliente", "Ingresos_Generados": {"$sum": "$finanzas.total_arriendo"}}},
    {"$sort": {"Ingresos_Generados": -1}},
]

PIPE_MULTAS_PEND = [
    {"$unwind": "$multas"},
    {"$match": {"multas.estado": "PENDIENTE"}},
    {"$group": {"_id": None, "Total_Por_Cobrar": {"$sum": "$multas.monto"}, "Cantidad_Multas": {"$sum": 1}}},
    {"$project": {"_id": 0, "Total_Por_Cobrar_CLP": "$Total_Por_Cobrar",
                  "Cantidad_Multas_Pendientes": "$Cantidad_Multas"}},
]

PIPE_DIAS_MARCA = [
    {"$group": {"_id": "$camion.marca", "PromedioDiasArriendo": {"$avg": "$fechas.dias_solicitados"}}},
    {"$sort": {"PromedioDiasArriendo": -1}},
]

PIPE_INGRESOS_MES = [
    {"$match": {"fechas.inicio": {"$type": "date"}}},
    {"$group": {"_id": {"$dateToString": {"format": "%Y-%m", "date": "$fechas.inicio"}},
                "Ingresos": {"$sum": "$finanzas.total_arriendo"}, "Arriendos": {"$sum": 1}}},
    {"$sort": {"_id": 1}},
]

PIPE_FACET = [
    {"$facet": {
        "Garantias": [
            {"$group": {"_id": "$finanzas.garantia_aplicada", "total": {"$sum": 1}}},
        ],
        "IngresosPorTipoCliente": [
            {"$group": {"_id": "$cliente.tipo_cliente", "ingresos": {"$sum": "$finanzas.total_arriendo"}}},
        ],
        "MultasPendientes": [
            {"$unwind": "$multas"},
            {"$match": {"multas.estado": "PENDIENTE"}},
            {"$group": {"_id": None, "monto_total": {"$sum": "$multas.monto"}, "cantidad": {"$sum": 1}}},
        ],
    }},
]

PIPE_DETALLE_PEND = [
    {"$unwind": "$multas"},
    {"$match": {"multas.estado": "PENDIENTE"}},
    {"$project": {"_id": 1, "cliente": "$cliente.nombre", "patente": "$camion.patente",
                  "id_multa": "$multas.id_multa", "tipo": "$multas.tipo", "monto": "$multas.monto"}},
    {"$sort": {"id_multa": 1}},
]

PIPE_CLIENTES_PEND = [
    {"$unwind": "$multas"},
    {"$match": {"multas.estado": "PENDIENTE"}},
    {"$group": {"_id": "$cliente.rut", "nombre": {"$first": "$cliente.nombre"},
                "total": {"$sum": "$multas.monto"}, "cantidad": {"$sum": 1}}},
    {"$sort": {"nombre": 1}},
]

PIPE_LISTA_CLIENTES = [
    {"$group": {"_id": "$cliente.rut", "nombre": {"$first": "$cliente.nombre"},
                "tipo": {"$first": "$cliente.tipo_cliente"}, "arriendos": {"$sum": 1}}},
    {"$sort": {"nombre": 1}},
]

PIPE_LOOKUP = [  # igual al de la Evaluacion 3: cada arriendo trae el taller de su camion (LEFT JOIN)
    {"$lookup": {"from": COLECCION_MANT, "localField": "camion.patente", "foreignField": "patente",
                 "as": "info_mantenimiento"}},
    {"$project": {"id_oracle": 1, "camion.patente": 1, "camion.marca": 1, "cliente.nombre": 1,
                  "info_mantenimiento.taller": 1, "info_mantenimiento.ultimo_mantenimiento": 1}},
    {"$sort": {"id_oracle": 1, "_id": 1}},
]

PIPE_TOTAL_MULTAS = [
    {"$group": {"_id": None, "n": {"$sum": {"$size": {"$ifNull": ["$multas", []]}}}}},
]
