import sys
try:
    import app
    a = getattr(app, 'app', None)
    print('imported app module, app attribute type:', type(a))
    print('has before_first_request:', hasattr(a, 'before_first_request'))
except Exception as e:
    print('Import failed:', repr(e))
    sys.exit(1)
