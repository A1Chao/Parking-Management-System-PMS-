try:
    import pymysql

    # Django 5.2+ checks mysqlclient version >= 2.2.1; satisfy it when using PyMySQL.
    pymysql.version_info = (2, 2, 7, "final", 0)
    pymysql.install_as_MySQLdb()
except ImportError:
    pass

