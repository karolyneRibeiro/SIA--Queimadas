# SQL do projeto

Esta pasta documenta o SQL SQLite embutido em `server/app/`. Os arquivos `.sql` são cópias de referência: o servidor **não os carrega nem os executa**. Em caso de divergência, o código Python é a fonte de verdade.

- `esquema.sql`: tabelas criadas pelos módulos de monitoramento, histórico de alertas, alertas automáticos, ocorrências analisadas e observações recentes.
- `operacoes.sql`: consultas e alterações usadas pelo servidor. Os marcadores `?` recebem valores do Python; cada bloco é independente e não deve ser executado em sequência como uma migração.
- `eventos_gpkg.sql`: consultas feitas no GeoPackage de eventos ativos fornecido pelo INPE. A tabela `eventos_ativos` pertence ao arquivo externo e não é criada pelo projeto.

O histórico de alertas também aceita bancos antigos sem as colunas `receipt_id` e `cloud_uid`; a inclusão condicional dessas colunas está indicada em `esquema.sql`. Os arquivos não contêm dados reais, credenciais ou cópias dos bancos locais.
