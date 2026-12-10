from data_server.datasource.services.connectors.mysql import MySQLConnector
from data_server.datasource.services.connectors.mongodb import MongoDBConnector
from data_server.datasource.services.connectors.hive import HiveConnector
from data_server.datasource.services.connectors.file import FileConnector
from data_server.datasource.services.connectors.postgres import PostgresConnector
from data_server.datasource.DatasourceModels import DataSourceTypeEnum
from data_server.datasource.schemas import DataSourceBase


def get_datasource_connector(datasource: DataSourceBase):
    if datasource.source_type == DataSourceTypeEnum.MYSQL.value:  # MySQL
        return MySQLConnector(datasource)
    elif datasource.source_type == DataSourceTypeEnum.MONGODB.value:  # MongoDB
        return MongoDBConnector(datasource)
    elif datasource.source_type == DataSourceTypeEnum.FILE.value:  # FILE
        return FileConnector(datasource)
    elif datasource.source_type == DataSourceTypeEnum.HIVE.value:  # Hive
        return HiveConnector(datasource)
    elif datasource.source_type == DataSourceTypeEnum.POSTGRES.value:  # PostgreSQL
        return PostgresConnector(datasource)
    else:
        raise ValueError(f"Unsupported data source type: {datasource.source_type}")