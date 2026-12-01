"""Importação: leitura dos 4 bancos, memória, cruzamento e proteção contra duplicar.

Usa arquivos sintéticos em pasta temporária; nenhum dado real é tocado.
"""
import shutil
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from financeiro.armazenamento import Repositorio
from financeiro.dominio import ENTRADA, MOVIMENTACAO, SAIDA, Transacao
from financeiro.importacao import (AUTOMATICO, IGNORADO, IGNORAR, JA_LANCADO, MOV_CONFIRMADA, PERGUNTAR, aprender, buscar_regra, chave_de,
                                   eh_titular, interpretar_fatura_inter, ler_arquivo, planejar, treinar_da_planilha)

TITULAR = "Fulano Beltrano da Silva"
PICPAY = '''data,hora,tipo,"origem / destino",valor,"forma de pagamento"
2026-03-10,08:00,"Pix enviado","FULANO BELTRANO DA SILVA","−R$ 1.000,00","Com saldo"
2026-03-10,09:00,"Pagamento realizado","C.P.F.L.","−R$ 150,00","Com saldo"
2026-03-11,09:00,"Pix enviado","Padaria Nova Ltda","−R$ 20,00","Com saldo"
2026-03-12,09:00,"Pix enviado","Padaria Nova Ltda","−R$ 30,00","Com saldo"
2026-03-13,09:00,"Pix recebido","Ciclano de Tal","+R$ 12,00",
2026-03-14,09:00,"Dinheiro guardado","No cofrinho X","−R$ 50,00","Com saldo"
2026-03-15,09:00,"Rendimento recebido","Rendimento de conta","+R$ 0,10",
2026-03-20,09:00,"Rendimento recebido","Rendimento de conta","+R$ 0,20",
'''
NUBANK = '''date,title,amount
2026-03-05,Sempre Vale Lj,"66,97"
2026-03-06,Raia352 - Parcela 1/2,"100,00"
2026-03-07,Loja X,"50,00"
2026-03-08,"Estorno de ""Loja X"" (Loja X)","- 10,00"
2026-03-10,Pagamento recebido,"- 1.000,00"
'''
NUBANK_CONTA = '''Data,Valor,Identificador,Descrição
05/03/2026,-25.50,abc,Compra no débito - Mercado Bom
06/03/2026,-300.00,def,Pagamento de fatura
07/03/2026,40.00,ghi,Transferência recebida pelo Pix - Ciclano - •••.1 - BANCO
'''
INTER = ''' Extrato Conta Corrente
Conta ;123
Período ;01/01/2026 a 04/11/2026
Saldo ;0,00

Data Lançamento;Histórico;Descrição;Valor;Saldo
31/03/2026;Resgate;Cdb Porq Obj Banco Inter S A;4.168,54;-27,20
31/03/2026;Pagamento efetuado;Pagamento Fatura - FULANO;-200,00;-4.307,17
22/03/2026;Crédito Evento B3;* Prov * Rendimento 10   Cpts11;0,90;0,90
25/03/2026;Crédito Evento B3;* Prov * Rendimento 1   Mcci11;1,00;0,90
20/03/2026;Pix enviado ;Wagner Mota;-500,00;134,12
15/03/2026;Pagamento efetuado;NU PAGAMENTOS SA;-77,00;0,00
14/03/2026;Aplicação;Cdb;-1,00;-1,00
'''
BB = '''"Data","Lançamento","Detalhes","N° documento","Valor","Tipo Lançamento"
"28/02/2026","Saldo Anterior","","","0,00",""
"03/03/2026","Recebimentos Diversos","43.828.151/0001-45 FUNDACAO DE AMPARO","202526","12.570,00","Entrada"
"03/03/2026","Pix - Enviado","03/03 08:40 Fulano Beltrano Da Silva","60301","-3.000,00","Saída"
"10/03/2026","Seguro de Vida","SEGURO DE VIDA","1780","-14,32","Saída"
"10/03/2026","Estorno de Débito","SEGURO DE VIDA","1780","14,32","Entrada"
"13/03/2026","Seguro de Vida","SEGURO DE VIDA","1780","-14,32","Saída"
"31/03/2026","S A L D O","","","0,00",""
'''
PICPAY_RECEBE = '''data,hora,tipo,"origem / destino",valor,"forma de pagamento"
2026-03-03,08:41,"Pix recebido","FULANO BELTRANO DA SILVA","+R$ 3.000,00",
'''
FATURA_INTER = """Total da sua fatura
CARTÃO 5555****1026
Data Movimentação Beneficiário Valor
24 de jan. 2026 MariaVitoriaDa (Parcela 04 de 04) - R$ 585,00
23 de abr. 2026 MP *CELSOMONARIP
A - R$ 45,00
26 de abr. 2026 PAGAMENTO ON LINE - + R$ 3.841,94
Total CARTÃO 5555****1026 R$ 630,00
CARTÃO 5555****8377
10 de mai. 2026 BlaBlaCar - R$ 19,99
12 de mai. 2026 BlaBlaCar - + R$ 19,99
Total CARTÃO 5555****8377 R$ 19,99
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.pasta, ignore_errors=True)
        self.repo = Repositorio(self.pasta / "dados")
        self.repo.definir_titular(TITULAR)

    def arquivo(self, nome, conteudo, codificacao="utf-8"):
        p = self.pasta / nome
        p.write_text(conteudo, encoding=codificacao)
        return p

    def plano(self, *arquivos):
        leituras = [ler_arquivo(a) for a in arquivos]
        for l in leituras:
            self.assertEqual(l.erro, "", l.arquivo)
        return planejar(leituras, self.repo.df, self.repo.conhecimento["regras"], set(self.repo.conhecimento["importados"]), TITULAR)


class TestChaves(unittest.TestCase):
    def test_variacoes_do_mesmo_lugar_viram_uma_chave(self):
        self.assertEqual(chave_de("RAIA352"), chave_de("Raia2535"))
        self.assertEqual(chave_de("ZUL Tag 22U4OX"), chave_de("ZUL Tag 23HZ8T"))
        self.assertEqual(chave_de("SEMPRE VALE LJ 28"), "sempre vale lj")
        self.assertEqual(chave_de("Ifd*Nccra Pizzaria Del"), "nccra pizzaria del")
        self.assertEqual(chave_de("SHELLBOX - 6702ed51-c1e7-4d67-a4b1-6dbc15ed17d3"), "shellbox")

    def test_parcela_nao_faz_parte_da_chave(self):
        self.assertEqual(chave_de("Raia352 - Parcela 1/2"), chave_de("Raia352"))
        self.assertEqual(chave_de("ZUL IPVA 1UJA8T (Parcela 05 de 10)"), "zul ipva")

    def test_nomes_com_digito_no_meio_sobrevivem(self):
        self.assertIn("cacademia", chave_de("I9cacademia"))
        self.assertEqual(chave_de("M4 PRODUTOS E SERVICOS LTDA"), "m4 produtos e servicos")

    def test_titular(self):
        self.assertTrue(eh_titular("RAFAEL APAR", "Rafael Aparecido da Silva"))
        self.assertTrue(eh_titular("Rafael Aparecido Da Silva", "Rafael Aparecido da Silva"))
        self.assertFalse(eh_titular("RAFAEL ZANIN", "Rafael Aparecido da Silva"))
        self.assertFalse(eh_titular("Rafael", "Rafael Aparecido da Silva"))
        self.assertFalse(eh_titular("Rafael Aparecido", ""))


class TestLeitura(Base):
    def test_picpay_ignora_cofrinho_e_agrupa_rendimento(self):
        l = ler_arquivo(self.arquivo("p.csv", PICPAY))
        self.assertEqual(l.banco, "PicPay")
        self.assertEqual(len(l.ignorados), 1)
        self.assertEqual(sum(1 for m in l.movimentos if m.agrupar), 2)

    def test_nubank_fatura(self):
        l = ler_arquivo(self.arquivo("n.csv", NUBANK))
        self.assertEqual((l.banco, l.documento), ("Nubank", "fatura"))
        self.assertEqual(l.movimentos[0].valor, -66.97)
        self.assertEqual(l.movimentos[1].parcela, (1, 2))
        self.assertEqual([m.natureza for m in l.movimentos][3:], ["estorno_compra", "pagamento_fatura"])
        self.assertEqual(l.movimentos[3].descricao, "Loja X")

    def test_nubank_conta(self):
        l = ler_arquivo(self.arquivo("nc.csv", NUBANK_CONTA))
        self.assertEqual((l.banco, l.documento), ("Nubank", "extrato"))
        self.assertEqual(l.movimentos[0].descricao, "Mercado Bom")
        self.assertEqual(l.movimentos[1].natureza, "pagamento_interno")
        self.assertEqual(l.movimentos[2].valor, 40.0)

    def test_inter_extrato(self):
        l = ler_arquivo(self.arquivo("i.csv", INTER))
        self.assertEqual(l.banco, "Inter")
        self.assertEqual(len(l.ignorados), 2)
        destino = next(m for m in l.movimentos if m.descricao.startswith("NU"))
        self.assertEqual(destino.destino, "Nu")

    def test_inter_fatura_junta_linha_quebrada_e_data_de_parcela(self):
        l = interpretar_fatura_inter(FATURA_INTER)
        self.assertEqual(l.aviso, "")
        nomes = [m.descricao for m in l.movimentos]
        self.assertIn("MP *CELSOMONARIPA", nomes)
        parcela = l.movimentos[0]
        self.assertEqual(parcela.parcela, (4, 4))
        self.assertEqual(parcela.data, date(2026, 4, 24))

    def test_inter_fatura_avisa_quando_soma_nao_bate(self):
        self.assertIn("não bate", interpretar_fatura_inter(FATURA_INTER.replace("R$ 630,00", "R$ 999,00")).aviso)

    def test_bb_latin1_e_debito_estornado(self):
        l = ler_arquivo(self.arquivo("b.csv", BB, "latin1"))
        self.assertEqual(l.banco, "Banco do Brasil")
        self.assertEqual(len(l.movimentos), 3)
        self.assertEqual(len(l.ignorados), 1)
        self.assertEqual(l.movimentos[0].descricao, "FUNDACAO DE AMPARO")

    def test_formato_desconhecido_nao_derruba(self):
        l = ler_arquivo(self.arquivo("x.csv", "qualquer,coisa\n1,2\n"))
        self.assertIn("não reconhecido", l.erro)
        self.assertEqual(l.movimentos, [])


class TestMemoria(Base):
    def test_pergunta_uma_vez_e_lembra(self):
        arq = self.arquivo("p.csv", PICPAY)
        plano = self.plano(arq)
        padaria = [l for l in plano.por_estado(PERGUNTAR) if l.chave == "padaria nova"]
        self.assertEqual(len(padaria), 2)
        l = padaria[0]
        l.categoria, l.subcategoria, l.tipo_saida, l.nome = "Lazer", "Comer fora", "Não essencial", "Padaria Nova"
        self.repo.registrar_importacao([], [(l, False)], [])
        novo = "data,hora,tipo,\"origem / destino\",valor,\"forma de pagamento\"\n2026-04-11,09:00,\"Pix enviado\",\"PADARIA NOVA LTDA\",\"−R$ 99,00\",\"Com saldo\"\n"
        plano2 = self.plano(self.arquivo("p2.csv", novo))
        linha = plano2.por_estado(AUTOMATICO)[0]
        self.assertEqual((linha.nome, linha.categoria, linha.subcategoria), ("Padaria Nova", "Lazer", "Comer fora"))

    def test_regra_separa_entrada_de_saida(self):
        regras = {"S:luiza": {"tipo": SAIDA, "categoria": "A"}}
        self.assertIsNone(buscar_regra(regras, 10, "luiza")[0])
        self.assertEqual(buscar_regra(regras, -10, "luiza")[0]["categoria"], "A")

    def test_regra_por_valor(self):
        regras = {"E:fundacao": {"por_valor": {"12570.00": {"tipo": ENTRADA, "categoria": "Rendas", "subcategoria": "Bolsa"},
                                               "1695.11": {"tipo": ENTRADA, "categoria": "INSS"}}}}
        self.assertEqual(buscar_regra(regras, 12570, "fundacao")[0]["subcategoria"], "Bolsa")
        self.assertEqual(buscar_regra(regras, 1695.11, "fundacao")[0]["categoria"], "INSS")
        self.assertIsNone(buscar_regra(regras, 500, "fundacao")[0])

    def test_parecido_pede_confirmacao_e_vem_preenchido(self):
        self.repo.conhecimento["regras"]["S:posto mediterraneo"] = {"tipo": SAIDA, "categoria": "Carro", "subcategoria": "Combustível"}
        csv = 'date,title,amount\n2026-03-05,Posto Mediterranio,"10,00"\n'
        linha = self.plano(self.arquivo("n.csv", csv)).por_estado(PERGUNTAR)[0]
        self.assertEqual(linha.categoria, "Carro")
        self.assertIn("Parecido", linha.motivo)

    def test_inicio_de_nome_conta_como_mesma_regra(self):
        self.repo.conhecimento["regras"]["S:sempre vale"] = {"tipo": SAIDA, "categoria": "Supermercado", "nome": "Sempre Vale"}
        csv = 'date,title,amount\n2026-03-05,Sempre Vale Lj,"10,00"\n'
        self.assertEqual(len(self.plano(self.arquivo("n.csv", csv)).por_estado(AUTOMATICO)), 1)

    def test_ignorar_e_lembrado(self):
        self.repo.conhecimento["regras"]["S:loja x"] = {"tipo": IGNORAR}
        csv = 'date,title,amount\n2026-03-05,Loja X,"10,00"\n'
        self.assertEqual(self.plano(self.arquivo("n.csv", csv)).por_estado(IGNORADO)[0].motivo, "Você pediu para ignorar")

    def test_treina_com_a_planilha(self):
        self.repo.adicionar([Transacao("Assai Atacadista", 50, SAIDA, date(2026, 1, 5), "Supermercado", "Essencial", "Nu"),
                             Transacao("Assai Atacadista", 60, SAIDA, date(2026, 1, 6), "Supermercado", "Essencial", "Nu"),
                             Transacao("Pix Fulano (divisão/outros)", 60, SAIDA, date(2026, 1, 6), "Outros", "Não essencial", "Nu")])
        regras = {"S:assai atacadista": {"tipo": SAIDA, "categoria": "Manual"}}
        self.assertEqual(treinar_da_planilha(self.repo.df, regras), 0)
        self.assertEqual(regras["S:assai atacadista"]["categoria"], "Manual")
        regras = {}
        self.assertEqual(treinar_da_planilha(self.repo.df, regras), 1)
        self.assertEqual(regras["S:assai atacadista"]["usos"], 2)


class TestCruzamento(Base):
    def test_transferencia_confirmada_nos_dois_extratos(self):
        plano = self.plano(self.arquivo("b.csv", BB, "latin1"), self.arquivo("p.csv", PICPAY_RECEBE))
        movs = plano.por_estado(MOV_CONFIRMADA)
        self.assertEqual(len(movs), 1)
        self.assertEqual((movs[0].de, movs[0].para, movs[0].valor), ("Banco do Brasil", "Picpay", 3000.0))

    def test_transferencia_sem_a_outra_ponta_pergunta_o_destino(self):
        linha = next(l for l in self.plano(self.arquivo("b.csv", BB, "latin1")).por_estado(PERGUNTAR) if l.tipo == MOVIMENTACAO)
        self.assertEqual((linha.de, linha.para), ("Banco do Brasil", ""))
        self.assertIn("Para onde", linha.motivo)

    def test_pix_paga_fatura_de_outro_banco(self):
        plano = self.plano(self.arquivo("p.csv", PICPAY), self.arquivo("n.csv", NUBANK))
        mov = plano.por_estado(MOV_CONFIRMADA)[0]
        self.assertEqual((mov.de, mov.para, mov.valor), ("Picpay", "Nu", 1000.0))

    def test_fora_da_janela_nao_confirma(self):
        tarde = PICPAY_RECEBE.replace("2026-03-03", "2026-03-20")
        self.assertEqual(self.plano(self.arquivo("b.csv", BB, "latin1"), self.arquivo("p.csv", tarde)).por_estado(MOV_CONFIRMADA), [])

    def test_homonimo_nao_vira_transferencia(self):
        csv = PICPAY.splitlines()[0] + '\n2026-03-10,08:00,"Pix enviado","FULANO COSTA","−R$ 80,00","Com saldo"\n'
        linha = self.plano(self.arquivo("p.csv", csv)).por_estado(PERGUNTAR)[0]
        self.assertEqual(linha.tipo, SAIDA)

    def test_fatura_e_extrato_do_mesmo_banco_se_anulam(self):
        extrato = INTER.replace("-200,00", "-3.841,94").replace("31/03/2026;Pagamento", "26/04/2026;Pagamento")
        plano = self.plano(self.arquivo("i.csv", extrato))
        self.assertTrue(any("próprio banco" in l.motivo for l in plano.por_estado(IGNORADO)))
        self.assertFalse(any("PAGAMENTO FATURA" in l.descricao.upper() for l in plano.linhas if l.estado in (AUTOMATICO, PERGUNTAR)))

    def test_estorno_abate_a_compra(self):
        plano = self.plano(self.arquivo("n.csv", NUBANK))
        linha = next(l for l in plano.linhas if l.descricao == "Loja X" and l.estado != IGNORADO)
        self.assertEqual(linha.valor, 40.0)
        self.assertTrue(any("abatido" in l.motivo for l in plano.por_estado(IGNORADO)))

    def test_rendimentos_viram_uma_linha_por_mes(self):
        plano = self.plano(self.arquivo("p.csv", PICPAY))
        rend = [l for l in plano.linhas if l.descricao == "Rendimento Picpay"]
        self.assertEqual(len(rend), 1)
        self.assertEqual(rend[0].valor, 0.3)


class TestPequenas(Base):
    def test_pix_pequeno_de_desconhecido_vira_carona_do_mes(self):
        csv = PICPAY.splitlines()[0] + """
2026-03-13,09:00,"Pix recebido","Ciclano de Tal","+R$ 12,00",
2026-03-14,09:00,"Pix recebido","Beltrana Souza","+R$ 25,00",
2026-04-01,09:00,"Pix recebido","Beltrana Souza","+R$ 12,00",
2026-04-02,09:00,"Pix recebido","Grande Pagador","+R$ 900,00",
"""
        leituras = [ler_arquivo(self.arquivo("p.csv", csv))]
        pequenas = {"limite": 60, "nome": "Carona", "categoria": "Carro", "subcategoria": "Caronas"}
        plano = planejar(leituras, self.repo.df, {}, set(), TITULAR, pequenas)
        caronas = plano.por_estado(AUTOMATICO)
        self.assertEqual([(l.valor, l.categoria, l.subcategoria) for l in caronas], [(37.0, "Carro", "Caronas"), (12.0, "Carro", "Caronas")])
        self.assertEqual(len(caronas[0].hashes), 2)
        self.assertEqual([l.descricao for l in plano.por_estado(PERGUNTAR)], ["Grande Pagador"])

    def test_regra_conhecida_vence_o_limite(self):
        csv = PICPAY.splitlines()[0] + '\n2026-03-13,09:00,"Pix recebido","Ciclano de Tal","+R$ 12,00",\n'
        regras = {"E:ciclano de tal": {"tipo": ENTRADA, "categoria": "Outros", "nome": "Ciclano"}}
        plano = planejar([ler_arquivo(self.arquivo("p.csv", csv))], self.repo.df, regras, set(), TITULAR, {"limite": 60, "nome": "Carona"})
        self.assertEqual(plano.por_estado(AUTOMATICO)[0].nome, "Ciclano")


class TestNaoDuplica(Base):
    def importar_tudo(self, plano):
        lanca = [l for l in plano.linhas if l.estado in (AUTOMATICO, MOV_CONFIRMADA)]
        for l in plano.por_estado(PERGUNTAR):
            if l.tipo == MOVIMENTACAO:
                l.de, l.para = (l.de or "Inter", l.para or "Inter")
                if l.de == l.para:
                    l.para = "Outra"
            else:
                l.categoria, l.nome, l.tipo_saida = "Outros", l.nome or "x", "Não essencial"
            lanca.append(l)
        hashes = [h for l in plano.linhas for h in l.hashes]
        self.repo.registrar_importacao([l.transacao() for l in lanca], [], hashes)
        return len(lanca)

    def test_mesmo_arquivo_duas_vezes(self):
        arq = self.arquivo("p.csv", PICPAY)
        n = self.importar_tudo(self.plano(arq))
        self.assertGreater(n, 0)
        antes = len(self.repo.df)
        plano = self.plano(arq)
        self.assertEqual([l for l in plano.linhas if l.estado in (AUTOMATICO, MOV_CONFIRMADA, PERGUNTAR)], [])
        self.assertEqual(len(self.repo.df), antes)

    def test_arquivos_com_periodo_sobreposto(self):
        a = self.arquivo("a.csv", PICPAY)
        b = self.arquivo("b.csv", PICPAY)
        self.assertGreater(self.plano(a, b).repetidos, 0)

    def test_compras_iguais_no_mesmo_dia_sao_mantidas(self):
        csv = 'date,title,amount\n2026-10-11,Rei do Malte,"10,00"\n2026-10-11,Rei do Malte,"10,00"\n'
        self.assertEqual(len(self.plano(self.arquivo("n.csv", csv)).por_estado(PERGUNTAR)), 2)

    def test_lancamento_manual_nao_duplica(self):
        self.repo.adicionar(Transacao("Sempre Vale", 66.97, SAIDA, date(2026, 3, 6), "Supermercado", "Essencial", "Nu"))
        csv = 'date,title,amount\n2026-03-05,Sempre Vale Lj,"66,97"\n'
        self.assertEqual(len(self.plano(self.arquivo("n.csv", csv)).por_estado(JA_LANCADO)), 1)

    def test_conflito_traz_a_linha_existente(self):
        self.repo.adicionar(Transacao("Mercadão", 66.97, SAIDA, date(2026, 3, 6), "Supermercado", "Essencial", "Nu", "", "Feira"))
        csv = 'date,title,amount\n2026-03-05,Sempre Vale Lj,"66,97"\n'
        linha = self.plano(self.arquivo("n.csv", csv)).por_estado(JA_LANCADO)[0]
        self.assertEqual(linha.existente["nome"], "Mercadão")
        self.assertEqual((linha.nome, linha.categoria, linha.subcategoria), ("Mercadão", "Supermercado", "Feira"))
        self.assertEqual(linha.decisao, "")

    def test_conflito_prefere_a_regra_conhecida(self):
        self.repo.conhecimento["regras"]["S:sempre vale lj"] = {"tipo": SAIDA, "categoria": "Mercado", "nome": "Sempre Vale", "tipo_saida": "Essencial"}
        self.repo.adicionar(Transacao("Manual", 10, SAIDA, date(2026, 3, 5), "Outros", "Essencial", "Nu"))
        csv = 'date,title,amount\n2026-03-05,Sempre Vale Lj,"10,00"\n'
        linha = self.plano(self.arquivo("n.csv", csv)).por_estado(JA_LANCADO)[0]
        self.assertEqual((linha.nome, linha.categoria), ("Sempre Vale", "Mercado"))

    def test_conflito_com_transferencia_manual_guarda_as_contas(self):
        self.repo.adicionar(Transacao("Pix manual", 3000, MOVIMENTACAO, date(2026, 3, 3), "", "", "Banco do Brasil", "Inter"))
        linha = next(l for l in self.plano(self.arquivo("b.csv", BB, "latin1")).por_estado(JA_LANCADO))
        self.assertEqual((linha.tipo, linha.de, linha.para), (MOVIMENTACAO, "Banco do Brasil", "Inter"))
        self.assertEqual(linha.transacao().entrada_em, "Inter")

    def test_substituir_remove_a_antiga_no_mesmo_passo(self):
        self.repo.adicionar(Transacao("Manual", 10, SAIDA, date(2026, 3, 5), "Outros", "Essencial", "Nu"))
        csv = 'date,title,amount\n2026-03-05,Loja,"10,00"\n'
        linha = self.plano(self.arquivo("n.csv", csv)).por_estado(JA_LANCADO)[0]
        self.repo.registrar_importacao([linha.transacao()], [], linha.hashes, [linha.existente["id"]])
        self.assertEqual(len(self.repo.df), 1)
        self.repo.desfazer()
        self.assertEqual(self.repo.df.iloc[0]["Nome"], "Manual")

    def test_transferencia_ja_na_planilha(self):
        self.repo.adicionar(Transacao("Pix", 3000, MOVIMENTACAO, date(2026, 3, 3), "", "", "Banco do Brasil", "Picpay"))
        plano = self.plano(self.arquivo("b.csv", BB, "latin1"), self.arquivo("p.csv", PICPAY_RECEBE))
        self.assertEqual(plano.por_estado(MOV_CONFIRMADA), [])
        self.assertTrue(any(l.tipo == MOVIMENTACAO for l in plano.por_estado(JA_LANCADO)))

    def test_desfazer_devolve_o_arquivo_e_a_memoria(self):
        arq = self.arquivo("p.csv", PICPAY)
        plano = self.plano(arq)
        l = next(x for x in plano.por_estado(PERGUNTAR) if x.tipo == SAIDA)
        l.categoria, l.tipo_saida = "Outros", "Não essencial"
        self.repo.registrar_importacao([l.transacao()], [(l, False)], l.hashes)
        self.assertTrue(self.repo.conhecimento["importados"])
        self.repo.desfazer()
        self.assertEqual(self.repo.conhecimento["importados"], [])
        self.assertEqual(self.repo.conhecimento["regras"], {})
        self.assertEqual(len(self.repo.df), 0)
        self.assertEqual(Repositorio(self.repo.pasta).conhecimento["regras"], {})


class TestSubcategoria(Base):
    def test_coluna_nova_persiste(self):
        self.repo.adicionar(Transacao("Sofá", 10, SAIDA, date(2026, 1, 1), "Casa", "Não essencial", "Nu", "", "Compras para a casa"))
        novo = Repositorio(self.repo.pasta)
        self.assertEqual(novo.df.iloc[0]["Subcategoria"], "Compras para a casa")
        self.assertEqual(novo.subcategorias("Casa"), ["Compras para a casa"])

    def test_planilha_antiga_sem_a_coluna_abre(self):
        import pandas as pd
        pasta = self.pasta / "antiga"
        pasta.mkdir()
        pd.DataFrame([{"Nome": "x", "Valor": 1, "Tipo de Transacao": "Saida", "Dia": 2, "Mês": "Março", "Ano": 2026, "Categoria": "A",
                       "Tipo de Saída": "", "Saída de": "Nu", "Entrada em": ""}]).to_excel(pasta / "gastos.xlsx", index=False)
        self.assertEqual(Repositorio(pasta).df.iloc[0]["Subcategoria"], "")

    def test_analise_por_subcategoria(self):
        from financeiro import analise
        self.repo.adicionar([Transacao("A", 30, SAIDA, date(2026, 1, 1), "Carro", "Não essencial", "Nu", "", "Combustível"),
                             Transacao("B", 10, SAIDA, date(2026, 1, 2), "Carro", "Não essencial", "Nu"),
                             Transacao("C", 99, SAIDA, date(2025, 1, 2), "Carro", "Não essencial", "Nu", "", "Combustível")])
        itens = analise.por_subcategoria(self.repo.df, "Carro", 2026)
        self.assertEqual([(i["nome"], i["valor"]) for i in itens], [("Combustível", 30.0), ("Sem subcategoria", 10.0)])

    def test_renomear_categoria_atualiza_regras(self):
        self.repo.conhecimento["regras"]["S:x"] = {"tipo": SAIDA, "categoria": "A"}
        self.repo.adicionar(Transacao("x", 1, SAIDA, date(2026, 1, 1), "A", "Essencial", "Nu"))
        self.repo.renomear_categoria("A", "B")
        self.assertEqual(self.repo.conhecimento["regras"]["S:x"]["categoria"], "B")


if __name__ == "__main__":
    unittest.main()
