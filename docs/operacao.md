# Operação

Comandos do dia a dia, backup, coleta automática, testes e problemas comuns. Rode tudo na pasta do projeto.

## Comandos

| Ação | Comando |
|---|---|
| Iniciar | `docker compose up -d --wait` |
| Aplicar mudanças no código | `docker compose up -d --build --wait` |
| Ver logs | `docker compose logs -f` |
| Parar, mantendo os dados | `docker compose down` |
| Ver a última coleta, o último backup e a próxima execução | `.\farejo estado` |
| Coletar e fazer backup | `.\farejo coletar` |
| Fazer só o backup | `.\farejo backup` |
| Restaurar um backup | `.\farejo restaurar backups\nome-do-arquivo.dump` |
| Agendar a coleta semanal | `.\farejo agendar` |
| Remover o agendamento | `.\farejo desagendar` |

> **Atenção:** `docker compose down -v` apaga o volume e **todos os dados** do banco.

## Coleta automática

O Agendador de Tarefas é um programa do próprio Windows que abre outros na hora marcada. O comando
abaixo cria nele uma única tarefa, *Farejo - coleta semanal*:

```powershell
.\farejo agendar
```

O padrão é segunda às 8h. Para mudar, rode de novo com outro dia ou hora:

```powershell
.\farejo agendar -Dia quarta -Hora 14:30
```

- O computador precisa estar ligado e com a sua sessão aberta. Se não estiver, a coleta roda quando você entrar.
- Se o Docker Desktop estiver fechado, a tarefa o abre e espera até 5 minutos.
- Se nenhuma fonte responder, tenta mais duas vezes, a cada 10 minutos.
- A tarefa usa a sua conta, sem guardar senha e sem permissão de administrador.
- Cada execução fica em *Configurações > Últimas execuções* e em `registros/coleta_AAAA-MM.log`.
- Depois de 8 dias sem coleta ou sem backup, o dashboard avisa.
- Se mudar a pasta do projeto de lugar, rode `.\farejo agendar` de novo.

## Backup

Rode na pasta do projeto. A coleta agendada já faz um backup ao terminar.

```powershell
.\farejo backup
```

O arquivo vai para a pasta `backups`, com data e hora no nome, e é conferido antes de ser aceito.
Nenhum backup antigo é apagado; de tempos em tempos, apague à mão os que não quiser mais.
Eles ficam neste computador: copie um para outro lugar, de vez em quando, para se proteger de um defeito no disco.

Para restaurar, **substituindo todos os dados atuais** pelos do arquivo:

```powershell
.\farejo restaurar backups\nome-do-arquivo.dump
```

O comando pede confirmação e guarda antes um backup dos dados atuais. O arquivo é restaurado ao lado,
e a troca só acontece se tudo der certo. Se a aplicação não funcionar com ele, os dados anteriores voltam.

Um backup antigo também serve: antes de a aplicação subir, o contêiner `preparar` aplica as migrações que faltarem
e refaz as permissões do usuário comum.

O `init.sql` cria as tabelas originais e só roda quando o volume está vazio. As mudanças
posteriores ficam em `database/migracoes`, numeradas, e cada uma roda uma única vez. Não edite
uma migração já aplicada; crie a seguinte.

## Testes

```powershell
docker compose run --rm testes
```

Os testes usam amostras locais e um banco temporário, apagado ao final. Não acessam a
internet nem alteram os seus dados.

Para conferir o Farejo em funcionamento, com os seus dados:

```powershell
docker compose exec app python -m tests.conferencia
```

Ela só lê. Percorre telas, filtros, busca, planilhas e referências, compara os números com o banco e
diz o que falhou. Aprovar tudo não prova que as fontes estejam corretas nem que continuem no ar.

Para ver no terminal o mesmo cálculo da aba *Firmeza do ranking*:

```powershell
docker compose exec app python -m src.robustez
```

Verificações de saúde:

```powershell
curl.exe -i http://127.0.0.1:8010/health
```

```powershell
curl.exe -i http://127.0.0.1:8010/health/db
```

## Problemas comuns

| Sintoma | Solução |
|---|---|
| `failed to connect to the docker API` | Abra o Docker Desktop e espere iniciar |
| `Defina POSTGRES_PASSWORD` ou `APP_DB_PASSWORD no arquivo .env` | Preencha a senha no `.env` |
| Porta 8010 ocupada | Altere `APP_PORT` no `.env` e use a nova porta no endereço |
| `/health/db` retorna 503, ou a aplicação não sobe | Veja `docker compose logs preparar app db` |
| Falha de senha após alterar o `.env` | `POSTGRES_PASSWORD` é gravada na criação do volume: volte à anterior. `APP_DB_PASSWORD` pode ser trocada; rode `docker compose up -d --wait` |
| O Claude não encontra o Farejo | Abra a sessão na pasta do Farejo, com o Docker aberto. Depois confira `CLAUDE_DB_PASSWORD` no `.env` |
| Aviso de coleta interrompida | Os dados anteriores continuam. Clique em *Coletar agora* |
| “O arquivo config/catalogo.json está com erro” | Desfaça a última edição do arquivo. Costuma ser vírgula ou aspas |
| Aviso de coleta atrasada | Clique em *Coletar agora* e confira a tarefa com `.\farejo estado` |
| `farejo` não é reconhecido | Entre na pasta do projeto e escreva `.\farejo`, com o ponto e a barra |
| Uma fonte falhou | Tente de novo mais tarde; o INPI, por exemplo, oscila |

## Remover o projeto

Apagar só a pasta não basta: a tarefa continuaria no Windows, e o banco, no Docker. Se quiser guardar
os dados, antes copie a pasta `backups` para outro lugar. Depois, na pasta do projeto:

1. Remova a tarefa do Windows:

   ```powershell
   .\farejo desagendar
   ```

2. Remova os containers, a imagem da aplicação e **todos os dados do banco**. Não há como desfazer:

   ```powershell
   docker compose down -v --rmi local
   ```

3. Apague a pasta do projeto.

O Docker Desktop e a imagem oficial do PostgreSQL continuam instalados, porque outros projetos podem usá-los.

## Demonstração na internet

A pasta `vitrine/` monta uma cópia das telas com um retrato fixo dos dados. Ela só tem arquivos: não usa banco nem
servidor, e nada do que a pessoa faz é gravado. Com o Farejo no ar, na pasta do projeto:

```powershell
python vitrine/gerar.py ../farejo-vitrine
```

O programa copia o banco para outro, temporário, trabalha só nessa cópia e a apaga no fim. Leva pouco mais de um minuto. Para
mudar só as telas e manter os dados, acrescente `--telas`.

Ficam de fora textos de matérias e estudos, autores, titulares que são pessoas, nomes de farmácias que não são de rede,
decisões, verificações, análises importadas e vagas. Se algo assim escapar, ou se uma tela mudar e uma troca de texto
não encaixar mais, o programa para e diz onde.

Gerar não publica. O endereço na internet só muda quando a pasta gerada é enviada de novo.
