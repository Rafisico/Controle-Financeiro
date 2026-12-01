# Controle Financeiro

Um programa simples para organizar o seu dinheiro: quanto entra, quanto sai, para onde vai e quanto sobra no fim do mês.

- **Tudo fica no seu computador.** Nada é enviado para a internet e não é preciso criar conta.
- **Seus dados ficam numa planilha do Excel** (`gastos.xlsx`), que você pode abrir quando quiser.
- **Importa extratos e faturas** dos principais bancos, para você não precisar digitar tudo.

---

## 1. Instalar

Você recebeu um destes dois arquivos. Os dois instalam o mesmo programa.

### Opção A: instalador (`ControleFinanceiro-…-instalador.exe`)

1. Dê dois cliques no arquivo.
2. Clique em **Avançar** até o fim. Não é preciso senha de administrador.
3. Pronto: o programa aparece no menu Iniciar (e na área de trabalho, se você marcou essa opção).

### Opção B: pasta portátil (`ControleFinanceiro-…-portatil.zip`)

1. Clique com o botão direito no arquivo e escolha **Extrair tudo…**.
2. Abra a pasta extraída e dê dois cliques em **Controle Financeiro.exe**.
3. Para facilitar: clique com o botão direito no `.exe` e escolha **Enviar para > Área de trabalho (criar atalho)**.

> **O Windows mostrou "O Windows protegeu o computador"?**
> Isso acontece com programas pequenos, que não são de uma grande empresa. Clique em **Mais informações** e depois em **Executar assim mesmo**. O aviso só aparece na primeira vez.

### No Mac (`ControleFinanceiro-…-Mac-….dmg`)

Use o arquivo certo para o seu Mac. Para saber qual é, clique no menu  > **Sobre Este Mac**:
- aparece **Apple M1, M2, M3…** → use o arquivo **Mac-AppleSilicon**;
- aparece **Intel** → use o arquivo **Mac-Intel**.

1. Dê dois cliques no arquivo `.dmg`.
2. Na janela que abrir, **arraste o Controle Financeiro para a pasta Aplicativos**.
3. Abra o programa pela pasta **Aplicativos** ou pelo Launchpad.

> **Na primeira vez, o Mac vai bloquear o programa** ("não foi possível verificar…"). Isso acontece com programas que não são distribuídos pela Apple. Para liberar:
> 1. Clique em **OK** (ou **Concluído**) na mensagem.
> 2. Abra **Ajustes do Sistema > Privacidade e Segurança**.
> 3. Role até o fim e clique em **Abrir Mesmo Assim**, ao lado do nome do Controle Financeiro.
> 4. Confirme com a sua senha. Pronto: das próximas vezes ele abre direto.
>
> O Mac também pode perguntar se o programa pode **acessar a pasta Documentos**. Clique em **Permitir**: é lá que ficam os seus dados.
>
> No Mac, os atalhos usam a tecla **⌘ Command** no lugar do **Ctrl** (⌘N, ⌘Z…).

---

## 2. Primeiros passos (5 minutos)

Faça nesta ordem e o resto fica fácil.

**Passo 1: cadastre suas contas.**
Vá em **Contas e categorias** e adicione cada lugar onde você tem dinheiro: banco, cartão, carteira, poupança…
Em cada conta, informe o **saldo inicial**: quanto havia na conta **no dia anterior ao primeiro lançamento** que você vai registrar. Assim os saldos que o programa mostra batem com os do banco.

> Vai começar a lançar a partir de hoje? Use o saldo de hoje.
> Vai importar extratos desde o dia 1º do mês? Use o saldo do fim do mês anterior.

**Passo 2: crie suas categorias.**
Ainda em **Contas e categorias**, crie as categorias que fazem sentido para você, por exemplo: *Mercado, Casa, Transporte, Lazer, Saúde, Salário*. Você pode criar mais depois, a qualquer momento.

**Passo 3: lance o que aconteceu.**
Use os botões no topo da tela:

| Botão | Quando usar | Exemplo |
|---|---|---|
| **Novo gasto** | Dinheiro que saiu | Mercado, conta de luz |
| **Entrada** | Dinheiro que chegou | Salário, Pix recebido |
| **Movimentar** | Dinheiro que passou de uma conta sua para outra | Pagar a fatura do cartão com a conta, guardar na poupança |

> **Importante:** pagar a fatura do cartão ou transferir para a poupança **não é gasto**, é uma **movimentação**. O dinheiro continua sendo seu, só mudou de lugar. Lançar como gasto contaria a mesma despesa duas vezes.

**Passo 4 (opcional): importe extratos.**
Em vez de digitar, veja a seção [Importar extratos](#4-importar-extratos-e-faturas).

---

## 3. As telas do programa

| Tela | Para que serve |
|---|---|
| **Painel** | Resumo do mês: quanto entrou, quanto saiu, o que sobrou, saldo de cada conta e os destaques. |
| **Transações** | A lista de tudo o que foi lançado. Dá para buscar, filtrar, editar (dois cliques) e apagar. |
| **Relatórios** | Gráficos do ano: categorias, evolução do saldo, dias em que você mais gasta… |
| **Orçamentos** | Defina um limite por categoria. O programa avisa quando você chega perto. |
| **Recorrências** | Contas que se repetem todo mês (aluguel, internet). Lance todas com um clique. |
| **Importar extratos** | Lê os arquivos que o seu banco fornece. |
| **Contas e categorias** | Seus cadastros. |
| **Ajustes** | Tema claro ou escuro, pasta dos dados e cópias de segurança. |

O mês que você está vendo aparece no topo. Use as setas ao lado dele (ou **Alt+←** e **Alt+→**) para trocar de mês.

### O botão Revisar

No topo da tela há o botão **Revisar**. Ele confere se **todo dinheiro tem origem e destino**:

- entrada sem a conta onde o dinheiro caiu;
- gasto sem a conta de onde o dinheiro saiu;
- conta escrita errado (ele sugere a certa);
- lançamentos sem categoria ou sem descrição;
- conta com saldo negativo, o que geralmente indica um lançamento faltando.

Quando há algo a corrigir, o botão mostra a quantidade, por exemplo **Revisar (3)**. Dê dois cliques no item para corrigir. Se estiver tudo certo, aparece um ✓ verde.

---

## 4. Importar extratos e faturas

Baixe o extrato ou a fatura no site ou no aplicativo do banco e envie na tela **Importar extratos**. Pode enviar vários arquivos de uma vez.

| Banco | O que baixar | Formato |
|---|---|---|
| Banco do Brasil | Extrato | CSV |
| Nubank | Fatura e extrato da conta | CSV |
| Inter | Extrato | CSV |
| Inter | Fatura | PDF |
| PicPay | Extrato | CSV ou Excel |

**Antes da primeira importação:** em **Importar extratos > O que o app já aprendeu**, escreva o **seu nome completo, como aparece nos Pix**. É assim que o programa reconhece transferências entre as suas próprias contas.

Depois de enviar os arquivos, o programa separa os lançamentos em abas:

- **A responder:** coisas que ele ainda não conhece. Diga o que é (gasto, entrada…) e a categoria. Precisa de uma categoria que ainda não existe? Clique em **+ nova**, ao lado do campo. **Ele guarda a resposta** e, da próxima vez, faz sozinho.
- **Automáticos:** o que ele já reconheceu.
- **Movimentações:** Pix entre as suas contas. Para isso funcionar, envie os extratos dos dois bancos juntos.
- **Conflitos:** parece já ter sido lançado. Você decide se mantém, substitui ou adiciona.

**Nada é gravado até você clicar em Lançar.** E se algo der errado, **Ctrl+Z** desfaz a importação inteira.

---

## 5. Seus dados

Os dados ficam na pasta **Documentos\Controle Financeiro**. O botão **Ajustes > Abrir pasta** leva até ela.

| Arquivo | O que é |
|---|---|
| `gastos.xlsx` | Todos os lançamentos. Abre normalmente no Excel. |
| `bancos.json`, `categorias.json` | Suas contas e categorias. |
| `config.json` | Tema, orçamentos, saldos iniciais e recorrências. |
| `conhecimento.json` | O que o programa aprendeu nas importações. |
| `backups\` | Cópias automáticas (as 30 mais recentes). |

**Cópias de segurança:** toda vez que você abre o programa e muda alguma coisa, ele guarda uma cópia antes. Para voltar a uma cópia: **Ajustes > Cópias de segurança > Restaurar**.

**Trocar de computador:** copie a pasta `Documentos\Controle Financeiro` inteira para o computador novo, no mesmo lugar, e instale o programa.

**Editar no Excel:** pode editar à vontade, mas **feche o Excel antes de mexer no programa**. Se a planilha estiver aberta, o programa não consegue salvar e avisa.

---

## 6. Dúvidas comuns

**Errei um lançamento. E agora?**
Aperte **Ctrl+Z** (ou a seta curva no topo) para desfazer. Ou vá em **Transações**, dê dois cliques no lançamento e corrija.

**O saldo de uma conta não bate com o do banco.**
Confira o saldo inicial em **Contas e categorias** e use o botão **Revisar**: quase sempre falta um lançamento, ou um pagamento de fatura foi lançado como gasto em vez de movimentação.

**Paguei a fatura do cartão. Como lanço?**
Como **Movimentar**: *de* a conta do banco *para* o cartão. Os gastos do cartão já foram lançados um a um.

**Atalhos úteis**

| Teclas | Ação |
|---|---|
| Ctrl+N | Novo gasto |
| Ctrl+E | Nova entrada |
| Ctrl+M | Nova movimentação |
| Ctrl+F | Buscar |
| Ctrl+R | Revisar |
| Ctrl+Z / Ctrl+Y | Desfazer / refazer |

A lista completa está em **Ajustes**.

---

## 7. Desinstalar

- **Instalador:** Configurações do Windows > Aplicativos > Controle Financeiro > Desinstalar.
- **Portátil:** apague a pasta.

Nos dois casos, **seus dados não são apagados**: eles continuam em `Documentos\Controle Financeiro`.

---

## Para desenvolvedores

<details>
<summary>Rodar pelo código, testes e gerar o instalador</summary>

Requer Python 3.13.

```
py -3.13 -m pip install -r requirements.txt
py -3.13 interface.py            # abre o aplicativo (ou dois cliques em iniciar.bat)
py -3.13 controle_financeiro.py  # versão de terminal
```

Rodando pelo código, os dados ficam em `Data/`, ao lado do código. No executável, ficam em `Documentos\Controle Financeiro`. A variável de ambiente `CF_DATA_DIR` permite escolher outra pasta.

**Testes** (usam pastas temporárias, nunca a planilha real):

```
py -3.13 -X utf8 -m unittest discover -s tests
```

**Gerar o executável e o instalador:**

```
py -3.13 -m pip install pyinstaller
py -3.13 empacotar.py
```

O resultado fica em `dist/`: a pasta do programa, o `.zip` portátil e, se o [Inno Setup 6](https://jrsoftware.org/isinfo.php) estiver instalado, o instalador. A pasta `Data/` nunca entra no pacote. A versão fica em `financeiro/__init__.py`.

**Versão para Mac:** só pode ser gerada num Mac. Pelo GitHub: aba **Actions > Gerar versão para Mac > Run workflow**. Em alguns minutos, os `.dmg` (Apple Silicon e Intel) aparecem em **Artifacts**, na página da execução. Num Mac local: `python3 empacotar.py`.

| Caminho | Conteúdo |
|---|---|
| `interface.py` | Abre o aplicativo |
| `controle_financeiro.py` | Versão de terminal |
| `empacotar.py`, `instalador.iss` | Geração do executável e do instalador |
| `.github/workflows/mac.yml` | Geração da versão para Mac no GitHub |
| `financeiro/dominio.py` | Regras: valores, datas, validação |
| `financeiro/armazenamento.py` | Planilha, cadastros, backups, desfazer |
| `financeiro/analise.py` | Cálculos dos relatórios e da revisão |
| `financeiro/importacao.py` | Leitura de extratos e faturas, memória de classificação, cruzamento entre bancos |
| `financeiro/ui/` | Tema, gráficos, diálogos, páginas, importação, revisão, janela |
| `tests/` | Testes automáticos |

</details>

---

<sub>Desenvolvido por Rafael Aparecido da Silva.</sub>
