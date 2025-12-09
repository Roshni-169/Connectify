from jinja2 import Environment, FileSystemLoader, TemplateSyntaxError
import sys
import os

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), '..', 'templates')
env = Environment(loader=FileSystemLoader(TEMPLATE_DIR))
try:
    tpl = env.get_template('feed.html')
    tpl.render(posts=[], user=None)
    print('OK: feed.html compiled and rendered (with empty context)')
except TemplateSyntaxError as e:
    print('TEMPLATE SYNTAX ERROR:', e)
    sys.exit(2)
except Exception as e:
    print('ERROR:', e)
    sys.exit(1)
