from django.http import QueryDict


def mutable_payload(data):
    # QueryDict.copy() intenta clonar los archivos temporales de cargas grandes.
    if isinstance(data, QueryDict):
        result = QueryDict("", mutable=True)
        for key, values in data.lists():
            result.setlist(key, list(values))
        return result
    return data.copy()
