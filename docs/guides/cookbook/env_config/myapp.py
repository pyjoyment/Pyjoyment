from Pyjoyment.Lite import *


# The defaults of the file, and the environment variables of MYAPP_ over them
plugin('TOMLConfig')
config = plugin('EnvConfig')

app.secrets = config['secrets']


@get('/')
def index(c):
    db = c.config('db')
    c.render(text=f'{c.config("name")}, with the database {db["host"]}:{db["port"]}')


app.start()
