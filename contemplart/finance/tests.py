from datetime import date, timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from contemplart.accounts.models import Customer
from contemplart.catalog.models import Product
from contemplart.cms.apps import GRUPO_OPERADOR
from contemplart.orders.models import Order, OrderItem
from contemplart.orders.services import recalcular_total

from .models import AccountPayable, AccountReceivable
from .services import resumo_financeiro, status_efetivo


def criar_pedido(status=Order.PENDING, preco='100.00', quantidade=1):
    cliente = Customer.objects.create(nome='Paróquia São José', tipo_cliente=Customer.RETAIL)
    produto = Product.objects.create(nome='Nossa Senhora', preco=Decimal(preco), quantidade_estoque=10)
    pedido = Order.objects.create(cliente=cliente, status=status)
    OrderItem.objects.create(pedido=pedido, produto=produto, quantidade=quantidade)
    recalcular_total(pedido)
    return pedido


class PedidoPagoGeraContaAReceberTests(TestCase):
    def test_pedido_pendente_nao_gera_conta(self):
        criar_pedido(status=Order.PENDING)
        self.assertFalse(AccountReceivable.objects.exists())

    def test_pagamento_gera_uma_conta_recebida(self):
        pedido = criar_pedido()
        pedido.status = Order.PAID
        pedido.save()

        conta = AccountReceivable.objects.get(pedido=pedido)
        self.assertEqual(conta.valor, Decimal('100.00'))
        self.assertEqual(conta.status, AccountReceivable.RECEIVED)
        self.assertIsNotNone(conta.recebido_em)

    def test_salvar_de_novo_nao_duplica(self):
        pedido = criar_pedido()
        pedido.status = Order.PAID
        pedido.save()
        pedido.save()
        pedido.status = Order.SHIPPED
        pedido.save()
        pedido.status = Order.COMPLETED
        pedido.save()

        self.assertEqual(AccountReceivable.objects.filter(pedido=pedido).count(), 1)

    def test_editar_pedido_pago_atualiza_valor_sem_duplicar(self):
        pedido = criar_pedido()
        pedido.status = Order.PAID
        pedido.save()
        item = pedido.itens.get()
        item.quantidade = 3
        item.save()
        recalcular_total(pedido)

        contas = AccountReceivable.objects.filter(pedido=pedido)
        self.assertEqual(contas.count(), 1)
        self.assertEqual(contas.get().valor, Decimal('300.00'))

    def test_recalculo_nao_sobrescreve_status_nem_data_de_recebimento(self):
        pedido = criar_pedido()
        pedido.status = Order.PAID
        pedido.save()
        recebido_em = timezone.now() - timedelta(days=10)
        AccountReceivable.objects.filter(pedido=pedido).update(recebido_em=recebido_em)

        pedido.save()

        self.assertEqual(AccountReceivable.objects.get(pedido=pedido).recebido_em, recebido_em)


class ContaVencidaTests(TestCase):
    hoje = date(2026, 12, 18)

    def pagar(self, dias, status=AccountPayable.PENDING, valor='50.00'):
        return AccountPayable.objects.create(
            descricao='Resina', categoria=AccountPayable.INSUMO, valor=Decimal(valor),
            data_vencimento=self.hoje + timedelta(days=dias), status=status,
        )

    def receber(self, dias, status=AccountReceivable.PENDING, valor='80.00'):
        return AccountReceivable.objects.create(
            descricao='Atacado', valor=Decimal(valor),
            data_vencimento=self.hoje + timedelta(days=dias), status=status,
        )

    def test_pendente_vencida_aparece_como_overdue(self):
        self.assertEqual(status_efetivo(self.pagar(-1), self.hoje), AccountPayable.OVERDUE)
        self.assertEqual(status_efetivo(self.receber(-1), self.hoje), AccountReceivable.OVERDUE)

    def test_vence_hoje_ainda_nao_esta_vencida(self):
        self.assertEqual(status_efetivo(self.pagar(0), self.hoje), AccountPayable.PENDING)

    def test_conta_paga_com_vencimento_passado_nao_e_vencida(self):
        self.assertEqual(status_efetivo(self.pagar(-5, AccountPayable.PAID), self.hoje), AccountPayable.PAID)

    def test_resumo_conta_vencidas(self):
        self.pagar(-3, valor='40.00')
        self.pagar(-1, AccountPayable.OVERDUE, valor='10.00')  # marcada à mão
        self.pagar(-10, AccountPayable.PAID)
        self.pagar(5)
        self.receber(-2, valor='25.00')
        self.receber(-2, AccountReceivable.RECEIVED)

        resumo = resumo_financeiro(self.hoje)

        self.assertEqual(resumo['pagar_vencidas'], 2)
        self.assertEqual(resumo['valor_pagar_vencido'], Decimal('50.00'))
        self.assertEqual(resumo['receber_vencidas'], 1)
        self.assertEqual(resumo['valor_receber_vencido'], Decimal('25.00'))

    def test_resumo_totais_e_receita_do_mes(self):
        self.pagar(-3, valor='40.00')
        self.pagar(5, valor='60.00')
        self.pagar(-10, AccountPayable.PAID, valor='999.00')
        self.receber(10, valor='80.00')
        self.receber(-2, AccountReceivable.RECEIVED, valor='200.00')   # dezembro
        self.receber(-30, AccountReceivable.RECEIVED, valor='500.00')  # novembro

        resumo = resumo_financeiro(self.hoje)

        self.assertEqual(resumo['total_a_pagar'], Decimal('100.00'))
        self.assertEqual(resumo['total_a_receber'], Decimal('80.00'))
        self.assertEqual(resumo['receita_mes'], Decimal('200.00'))


class DashboardFinanceiroViewTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_superuser('admin', 'admin@example.com', 'senha')
        self.operador = User.objects.create_user('operador', password='senha')
        self.operador.groups.add(Group.objects.get(name=GRUPO_OPERADOR))
        self.url = reverse('financeiro:dashboard')
        AccountPayable.objects.create(
            descricao='Fornecedor de resina', categoria=AccountPayable.INSUMO, valor=Decimal('123.45'),
            data_vencimento=timezone.localdate() - timedelta(days=2),
        )

    def test_admin_ve_dashboard_com_conta_vencida(self):
        self.client.force_login(self.admin)
        resposta = self.client.get(self.url)
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, 'Fornecedor de resina')
        self.assertEqual(resposta.context['pagar_vencidas'], 1)

    def test_dashboard_e_somente_leitura(self):
        self.client.force_login(self.admin)
        resposta = self.client.get(self.url)
        self.assertNotContains(resposta, '<form method="post"')
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_operador_nao_acessa(self):
        # O Wagtail transforma PermissionDenied em redirect para a home do painel.
        self.client.force_login(self.operador)
        resposta = self.client.get(self.url)
        self.assertRedirects(resposta, reverse('wagtailadmin_home'), fetch_redirect_response=False)

    def test_home_do_painel_mostra_link_so_para_quem_ve_financeiro(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('wagtailadmin_home')), self.url)
        self.client.force_login(self.operador)
        self.assertNotContains(self.client.get(reverse('wagtailadmin_home')), self.url)
