<#
Operação do Farejo no Windows: backup, restauração, coleta e agendamento.
Chamado por 'farejo.cmd', na pasta do projeto. Compatível com o PowerShell 5.1, que já vem no Windows.

  .\farejo estado                       Mostra a última coleta, o último backup e a próxima execução
  .\farejo backup                       Copia o banco para a pasta backups
  .\farejo restaurar <arquivo>          Troca os dados atuais pelos de um backup
  .\farejo coletar                      Coleta agora e faz backup em seguida
  .\farejo agendar [-Dia] [-Hora]       Agenda a coleta semanal (padrão: segunda, 08:00)
  .\farejo desagendar                   Remove o agendamento
#>
param(
    [Parameter(Position = 0)][string]$Acao = 'ajuda',
    [Parameter(Position = 1)][string]$Arquivo,
    [string]$Dia = 'segunda',
    [string]$Hora = '08:00',
    # Usado pelo Agendador: marca a execução como automática.
    [switch]$Agendada,
    # Pula a confirmação da restauração. Só para testes automáticos.
    [switch]$SemPerguntar
)

$ErrorActionPreference = 'Stop'
$Raiz = Split-Path -Parent $PSScriptRoot
$Backups = Join-Path $Raiz 'backups'
$Registros = Join-Path $Raiz 'registros'
$Tarefa = 'Farejo - coleta semanal'
$Origem = if ($Agendada) { 'agendada' } else { 'manual' }
$MinutosPeloDocker = 5
$TentativasDeColeta = 3
$MinutosEntreTentativas = 10
$script:Registro = $null

Set-Location -LiteralPath $Raiz
# O Docker escreve em UTF-8. Sem janela, a troca pode falhar, e só os acentos do registro sofrem.
$OutputEncoding = New-Object System.Text.UTF8Encoding $false
try { [Console]::OutputEncoding = $OutputEncoding } catch { }

function Write-Linha([string]$Texto) {
    Write-Host $Texto
    if ($script:Registro) {
        "$(Get-Date -Format 'dd/MM/yyyy HH:mm:ss')  $Texto" |
            Out-File -LiteralPath $script:Registro -Append -Encoding utf8
    }
}

# Roda um comando do Docker, mostra e registra a saída. O código fica em $LASTEXITCODE.
# Passa pelo cmd porque o PowerShell 5.1 transforma em erro tudo o que o programa avisa.
function Invoke-Docker([string]$Comando, [switch]$Silencioso) {
    $script:Saida = @()
    # Linha a linha: numa coleta, dá para acompanhar o andamento.
    cmd /c "docker $Comando 2>&1" | ForEach-Object {
        $script:Saida += $_
        if (-not $Silencioso) { Write-Linha "  $_" }
    }
}

function Assert-Docker([string]$Problema) {
    if ($LASTEXITCODE -ne 0) {
        foreach ($linha in $script:Saida) { Write-Linha "  $linha" }
        throw $Problema
    }
}

# O SQL vai pela entrada padrão: evita aspas no meio do comando.
function Invoke-Sql([string]$Banco, [string]$Sql, [switch]$SemAvisos) {
    $descarte = if ($SemAvisos) { ' 2> /dev/null' } else { '' }
    $saida = $Sql | docker compose exec -T db sh -c "PGOPTIONS=--client-min-messages=warning psql -X -q -A -t -v ON_ERROR_STOP=1 -v atual=`$POSTGRES_DB -U `$POSTGRES_USER -d $Banco -f -$descarte"
    if ($LASTEXITCODE -ne 0) { throw 'O banco recusou a operação.' }
    return $saida
}

function Start-Farejo([switch]$SoBanco) {
    Invoke-Docker 'info' -Silencioso
    if ($LASTEXITCODE -ne 0) {
        $programa = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
        if (-not (Test-Path -LiteralPath $programa)) { throw 'O Docker Desktop não foi encontrado.' }
        Write-Linha 'Abrindo o Docker Desktop...'
        Start-Process -FilePath $programa
        $limite = (Get-Date).AddMinutes($MinutosPeloDocker)
        do {
            if ((Get-Date) -gt $limite) { throw "O Docker não respondeu em $MinutosPeloDocker minutos." }
            Start-Sleep -Seconds 5
            Invoke-Docker 'info' -Silencioso
        } while ($LASTEXITCODE -ne 0)
    }
    $servico = if ($SoBanco) { ' db' } else { '' }
    Invoke-Docker "compose up -d --wait$servico" -Silencioso
    Assert-Docker 'O Farejo não iniciou.'
}

function New-Backup([string]$Prefixo = 'farejo') {
    Start-Farejo -SoBanco
    New-Item -ItemType Directory -Force -Path $Backups | Out-Null
    $nome = "${Prefixo}_$(Get-Date -Format 'yyyy-MM-dd_HHmmss').dump"
    $destino = Join-Path $Backups $nome
    # Só recebe o nome final depois de conferido: um .dump na pasta é sempre um backup inteiro.
    $parcial = "$destino.parcial"
    # A proteção de pastas do Windows às vezes impede o Docker de gravar em Documentos.
    # Por isso ele grava na pasta temporária, e o PowerShell traz o arquivo.
    $temporario = Join-Path ([IO.Path]::GetTempPath()) "$nome.parcial"
    try {
        Invoke-Docker 'compose exec -T db sh -c "pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/farejo.dump && pg_restore -l /tmp/farejo.dump > /dev/null && sha256sum /tmp/farejo.dump"' -Silencioso
        Assert-Docker 'O banco não gerou o backup.'
        $esperado = ("$($script:Saida | Select-Object -Last 1)" -split ' ')[0]
        Invoke-Docker "compose cp db:/tmp/farejo.dump `"$temporario`"" -Silencioso
        Assert-Docker 'O backup não pôde ser copiado para fora do banco.'
        Copy-Item -LiteralPath $temporario -Destination $parcial
        if ((Get-FileHash -LiteralPath $parcial -Algorithm SHA256).Hash -ne $esperado) {
            throw 'O arquivo copiado é diferente do original.'
        }
        Move-Item -LiteralPath $parcial -Destination $destino
    }
    catch {
        if (Test-Path -LiteralPath $parcial) { Remove-Item -LiteralPath $parcial }
        Add-Rodada 'falha' $_.Exception.Message
        throw
    }
    finally {
        if (Test-Path -LiteralPath $temporario) { Remove-Item -LiteralPath $temporario }
        Invoke-Docker 'compose exec -T db rm -f /tmp/farejo.dump' -Silencioso
    }
    Add-Rodada 'sucesso' $nome
    Write-Linha "Backup pronto: backups\$nome ($([math]::Round((Get-Item -LiteralPath $destino).Length / 1KB)) KB)"
    $script:UltimoBackup = $destino
}

# Aparece no dashboard. Não pode derrubar um backup que deu certo.
function Add-Rodada([string]$Status, [string]$Detalhe) {
    try {
        $texto = $Detalhe -replace "'", "''"
        Invoke-Sql '$POSTGRES_DB' ("INSERT INTO rodadas (tipo, origem, status, finalizada_em, detalhe) " +
            "VALUES ('backup', '$Origem', '$Status', now(), '$texto');") -SemAvisos | Out-Null
    }
    catch { Write-Linha 'Aviso: o resultado do backup não pôde ser anotado no dashboard.' }
}

function Restore-Backup([string]$Caminho) {
    if (-not $Caminho) { throw 'Diga qual arquivo restaurar. Exemplo: .\farejo restaurar backups\arquivo.dump' }
    if (-not (Test-Path -LiteralPath $Caminho -PathType Leaf)) { throw "Arquivo não encontrado: $Caminho" }
    $Caminho = (Resolve-Path -LiteralPath $Caminho).Path
    Start-Farejo -SoBanco
    try {
        Invoke-Docker "compose cp `"$Caminho`" db:/tmp/restaurar.dump" -Silencioso
        Assert-Docker 'O arquivo não pôde ser enviado ao banco.'
        Invoke-Docker 'compose exec -T db pg_restore -l /tmp/restaurar.dump' -Silencioso
        if ($LASTEXITCODE -ne 0 -or -not ($script:Saida -match 'TABLE DATA public eventos ')) {
            throw 'Este arquivo não é um backup do Farejo, ou está danificado. Nada foi alterado.'
        }
        if (-not $SemPerguntar) {
            Write-Host "Os dados atuais serão trocados pelos de $(Split-Path -Leaf $Caminho)."
            Write-Host 'Antes disso, um backup dos dados atuais será feito.'
            if ((Read-Host 'Digite RESTAURAR para continuar') -cne 'RESTAURAR') {
                Write-Host 'Cancelado. Nada foi alterado.'
                return
            }
        }
        New-Backup 'antes-de-restaurar'

        # Restaura ao lado. Os dados atuais só saem de cena se tudo der certo.
        Invoke-Sql 'postgres' 'DROP DATABASE IF EXISTS farejo_restauracao; CREATE DATABASE farejo_restauracao;' | Out-Null
        Invoke-Docker 'compose exec -T db sh -c "pg_restore -U $POSTGRES_USER -d farejo_restauracao --no-owner --no-privileges --exit-on-error --single-transaction /tmp/restaurar.dump"' -Silencioso
        if ($LASTEXITCODE -ne 0) {
            foreach ($linha in $script:Saida) { Write-Linha "  $linha" }
            Invoke-Sql 'postgres' 'DROP DATABASE farejo_restauracao;' | Out-Null
            throw 'O arquivo não pôde ser restaurado. Os dados atuais continuam como estavam.'
        }
        Invoke-Docker 'compose stop app' -Silencioso
        Assert-Docker 'A aplicação não parou. Os dados atuais continuam como estavam.'
        try {
            Invoke-Sql 'postgres' ('DROP DATABASE IF EXISTS farejo_anterior; BEGIN; ' +
                'ALTER DATABASE :"atual" RENAME TO farejo_anterior; ' +
                'ALTER DATABASE farejo_restauracao RENAME TO :"atual"; COMMIT;') | Out-Null
        }
        catch {
            Invoke-Sql 'postgres' 'DROP DATABASE IF EXISTS farejo_restauracao;' | Out-Null
            Start-Farejo
            throw 'A troca não foi feita, talvez por outro programa ligado ao banco. Os dados atuais continuam como estavam.'
        }
        try {
            # Traz um backup antigo para a estrutura atual e devolve as permissões da aplicação.
            Invoke-Docker 'compose run --rm -T preparar' -Silencioso
            Assert-Docker 'O banco restaurado não pôde ser preparado.'
            Start-Farejo
            Invoke-Docker 'compose exec -T app python -c "import urllib.request as u; u.urlopen(''http://127.0.0.1:8000/health/db'', timeout=10)"' -Silencioso
            if ($LASTEXITCODE -ne 0) { throw 'Estrutura incompleta.' }
        }
        catch {
            Invoke-Docker 'compose stop app' -Silencioso
            Invoke-Sql 'postgres' ('BEGIN; ALTER DATABASE :"atual" RENAME TO farejo_restauracao; ' +
                'ALTER DATABASE farejo_anterior RENAME TO :"atual"; COMMIT; ' +
                'DROP DATABASE farejo_restauracao;') | Out-Null
            Start-Farejo
            throw 'O Farejo não funcionou com o backup escolhido. Os dados anteriores foram recolocados.'
        }
        Invoke-Sql 'postgres' 'DROP DATABASE farejo_anterior;' | Out-Null
        # O registro do backup de segurança ficou no banco que saiu; anota no que entrou.
        Add-Rodada 'sucesso' (Split-Path -Leaf $script:UltimoBackup)
        Write-Linha "Restaurado: $(Split-Path -Leaf $Caminho)."
        Write-Linha "Para desfazer: .\farejo restaurar backups\$(Split-Path -Leaf $script:UltimoBackup)"
    }
    finally { Invoke-Docker 'compose exec -T db rm -f /tmp/restaurar.dump' -Silencioso }
}

function Start-Coleta {
    New-Item -ItemType Directory -Force -Path $Registros | Out-Null
    $script:Registro = Join-Path $Registros "coleta_$(Get-Date -Format 'yyyy-MM').log"
    Write-Linha "Coleta $Origem"
    Start-Farejo
    $opcao = if ($Agendada) { ' --agendada' } else { '' }
    for ($vez = 1; ; $vez++) {
        Invoke-Docker "compose exec -T app python -m src.coleta$opcao"
        $codigo = $LASTEXITCODE
        # 1: nenhuma fonte respondeu, o que costuma ser falta de internet. Vale esperar.
        if ($codigo -ne 1 -or $vez -ge $TentativasDeColeta -or -not $Agendada) { break }
        Write-Linha "Nenhuma fonte respondeu. Nova tentativa em $MinutosEntreTentativas minutos."
        Start-Sleep -Seconds ($MinutosEntreTentativas * 60)
    }
    # Mesmo com falha na coleta, o que já está guardado merece cópia.
    New-Backup
    if ($codigo -eq 2) { Write-Linha 'Outra coleta já estava em andamento.' }
    elseif ($codigo -ne 0) { throw 'A coleta falhou. O backup foi feito.' }
}

function Register-Coleta {
    $dias = @{ domingo = 'Sunday'; segunda = 'Monday'; terca = 'Tuesday'; quarta = 'Wednesday'
               quinta = 'Thursday'; sexta = 'Friday'; sabado = 'Saturday' }
    if (-not $dias.ContainsKey($Dia)) { throw 'Use um destes dias: domingo, segunda, terca, quarta, quinta, sexta ou sabado.' }
    if ($Hora -notmatch '^([01]\d|2[0-3]):[0-5]\d$') { throw 'Escreva a hora com dois números de cada lado. Exemplo: 08:00' }
    $acaoDaTarefa = New-ScheduledTaskAction -Execute 'powershell.exe' -WorkingDirectory $Raiz -Argument (
        "-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$PSCommandPath`" coletar -Agendada")
    $gatilho = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $dias[$Dia] -At $Hora
    # StartWhenAvailable: se o computador estava desligado na hora, roda quando ele ligar.
    $regras = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
    # Roda como o próprio usuário, sem senha guardada e sem privilégio de administrador.
    $quem = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $Tarefa -Action $acaoDaTarefa -Trigger $gatilho -Settings $regras `
        -Principal $quem -Description 'Coleta as fontes públicas e faz backup do banco do Farejo.' -Force | Out-Null
    Write-Linha "Agendada: toda semana, $Dia, às $Hora."
    Show-Proxima
}

function Show-Proxima {
    $agendamento = Get-ScheduledTask -TaskName $Tarefa -ErrorAction SilentlyContinue
    if (-not $agendamento) { Write-Host 'Próxima coleta automática: não agendada. Use .\farejo agendar'; return }
    if ($agendamento.State -eq 'Disabled') { Write-Host 'Próxima coleta automática: a tarefa está desativada no Agendador.'; return }
    Write-Host "Próxima coleta automática: $((Get-ScheduledTaskInfo -TaskName $Tarefa).NextRunTime.ToString('dd/MM/yyyy HH:mm'))"
}

function Show-Estado {
    Invoke-Docker 'compose ps --format "{{.Service}}: {{.Status}}"' -Silencioso
    if ($LASTEXITCODE -ne 0) { Write-Host 'O Docker não está aberto.' }
    elseif (-not $script:Saida) { Write-Host 'O Farejo está parado. Para iniciar: docker compose up -d --wait' }
    else {
        foreach ($linha in $script:Saida) { Write-Host $linha }
        $sql = "SET timezone = 'America/Sao_Paulo'; SELECT coalesce(to_char(max(finalizada_em), " +
            "'DD/MM/YYYY HH24:MI'), 'nenhuma') FROM execucoes WHERE tipo = 'coleta' AND status = 'sucesso';"
        Write-Host "Última coleta: $(Invoke-Sql '$POSTGRES_DB' $sql)"
    }
    $ultimo = Get-ChildItem -LiteralPath $Backups -Filter *.dump -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime | Select-Object -Last 1
    if ($ultimo) { Write-Host "Último backup: $($ultimo.Name), de $($ultimo.LastWriteTime.ToString('dd/MM/yyyy HH:mm'))" }
    else { Write-Host 'Último backup: nenhum. Use .\farejo backup' }
    Show-Proxima
}

try {
    switch ($Acao) {
        'estado' { Show-Estado }
        'backup' { New-Backup }
        'restaurar' { Restore-Backup $Arquivo }
        'coletar' { Start-Coleta }
        'agendar' { Register-Coleta }
        'desagendar' {
            if (Get-ScheduledTask -TaskName $Tarefa -ErrorAction SilentlyContinue) {
                Unregister-ScheduledTask -TaskName $Tarefa -Confirm:$false
                Write-Host 'Agendamento removido. Os dados e os backups continuam.'
            }
            else { Write-Host 'Não havia agendamento.' }
        }
        default { (Get-Content -LiteralPath $PSCommandPath -Encoding UTF8 -TotalCount 12)[4..9] | Write-Host }
    }
}
catch {
    Write-Linha "Erro: $($_.Exception.Message)"
    exit 1
}
exit 0
