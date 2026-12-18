from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse

from contemplart.accounts.models import Customer
from contemplart.catalog.models import Product

from .models import Order, OrderItem
from .services import sincronizar_estoque


class EstoqueTestBase(TestCase):
    def setUp(self):
        self.cliente = Customer.objects.create(nome='Maria', tipo_cliente=Customer.RETAIL)
        self.imagem = Product.objects.create(nome='São José 20cm', preco=Decimal('90'), quantidade_estoque=5)
        self.stl = Product.objects.create(
            nome='STL Nossa Senhora', preco=Decimal('30'), tipo_produto=Product.DIGITAL,
        )

    def pedido(self, *itens, status=Order.PENDING):
        pedido = Order.objects.create(cliente=self.cliente, status=status)
        for produto, quantidade in itens:
            OrderItem.objects.create(pedido=pedido, produto=produto, quantidade=quantidade)
        return pedido

    def mudar_status(self, pedido, status):
        pedido.status = status
        pedido.save()
        return sincronizar_estoque(pedido)

    def estoque(self, produto=None):
        produto = produto or self.imagem
        produto.refresh_from_db()
        return produto.quantidade_estoque


class BaixaDeEstoqueTests(EstoqueTestBase):
    def test_pedido_pendente_nao_baixa(self):
        pedido = self.pedido((self.imagem, 2))
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 5)

    def test_marcar_como_pago_baixa(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        self.assertEqual(self.estoque(), 3)
        self.assertEqual(pedido.itens.get().quantidade_baixada, 2)

    def test_pedido_que_ja_entra_pago_baixa(self):
        pedido = self.pedido((self.imagem, 1), status=Order.COMPLETED)
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 4)

    def test_nao_baixa_duas_vezes(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        sincronizar_estoque(pedido)
        self.mudar_status(pedido, Order.SHIPPED)
        self.mudar_status(pedido, Order.COMPLETED)
        self.assertEqual(self.estoque(), 3)

    def test_produto_digital_nao_mexe_em_estoque(self):
        pedido = self.pedido((self.stl, 3), (self.imagem, 1))
        self.mudar_status(pedido, Order.PAID)
        self.assertIsNone(self.estoque(self.stl))
        self.assertEqual(pedido.itens.get(produto=self.stl).quantidade_baixada, 0)
        self.assertEqual(self.estoque(), 4)

    def test_produto_fisico_sem_controle_de_estoque_nao_mexe(self):
        avulso = Product.objects.create(nome='Peça avulsa', preco=Decimal('10'))
        pedido = self.pedido((avulso, 4))
        self.assertEqual(self.mudar_status(pedido, Order.PAID), [])
        self.assertIsNone(self.estoque(avulso))


class EstoqueNuncaNegativoTests(EstoqueTestBase):
    def test_falta_de_estoque_vira_sob_encomenda_e_para_em_zero(self):
        pedido = self.pedido((self.imagem, 8))
        sob_encomenda = self.mudar_status(pedido, Order.PAID)

        self.assertEqual(self.estoque(), 0)
        item = pedido.itens.get()
        self.assertEqual(item.quantidade_baixada, 5)
        self.assertEqual(sob_encomenda, [item])

    def test_estoque_zero_aceita_pedido_sob_encomenda(self):
        self.imagem.quantidade_estoque = 0
        self.imagem.save()
        pedido = self.pedido((self.imagem, 2))
        sob_encomenda = self.mudar_status(pedido, Order.PAID)

        self.assertEqual(self.estoque(), 0)
        self.assertEqual(pedido.itens.get().quantidade_baixada, 0)
        self.assertEqual(len(sob_encomenda), 1)

    def test_dois_pedidos_disputando_o_mesmo_estoque(self):
        primeiro = self.pedido((self.imagem, 4))
        segundo = self.pedido((self.imagem, 4))
        self.mudar_status(primeiro, Order.PAID)
        self.mudar_status(segundo, Order.PAID)

        self.assertEqual(self.estoque(), 0)
        self.assertEqual(segundo.itens.get().quantidade_baixada, 1)

    def test_banco_recusa_estoque_negativo(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            Product.objects.filter(pk=self.imagem.pk).update(quantidade_estoque=-1)


class DevolucaoDeEstoqueTests(EstoqueTestBase):
    def test_cancelar_pedido_pago_devolve(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        self.mudar_status(pedido, Order.CANCELLED)

        self.assertEqual(self.estoque(), 5)
        self.assertIsNone(pedido.itens.get().quantidade_baixada)

    def test_cancelar_devolve_so_o_que_saiu_do_estoque(self):
        pedido = self.pedido((self.imagem, 8))  # 5 do estoque + 3 sob encomenda
        self.mudar_status(pedido, Order.PAID)
        self.mudar_status(pedido, Order.CANCELLED)
        self.assertEqual(self.estoque(), 5)

    def test_cancelar_pedido_pendente_nao_mexe(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.CANCELLED)
        self.assertEqual(self.estoque(), 5)

    def test_voltar_para_pendente_devolve_e_pagar_de_novo_baixa(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        self.mudar_status(pedido, Order.PENDING)
        self.assertEqual(self.estoque(), 5)
        self.mudar_status(pedido, Order.PAID)
        self.assertEqual(self.estoque(), 3)

    def test_aumentar_quantidade_de_item_pago(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        item = pedido.itens.get()
        item.quantidade = 4
        item.save()
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 1)

    def test_diminuir_quantidade_de_item_pago(self):
        pedido = self.pedido((self.imagem, 4))
        self.mudar_status(pedido, Order.PAID)
        item = pedido.itens.get()
        item.quantidade = 1
        item.save()
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 4)

    def test_trocar_produto_de_item_pago_devolve_ao_antigo(self):
        outro = Product.objects.create(nome='Santo Antônio', preco=Decimal('80'), quantidade_estoque=3)
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        item = pedido.itens.get()
        item.produto = outro
        item.save()
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 5)
        self.assertEqual(self.estoque(outro), 1)

    def test_remover_item_de_pedido_pago_devolve(self):
        pedido = self.pedido((self.imagem, 2))
        self.mudar_status(pedido, Order.PAID)
        pedido.itens.get().delete()
        self.assertEqual(self.estoque(), 5)

    def test_venda_historica_marcada_como_processada_nao_baixa(self):
        # Vendas importadas/anteriores à baixa automática têm quantidade_baixada = 0.
        pedido = self.pedido((self.imagem, 2), status=Order.PAID)
        pedido.itens.update(quantidade_baixada=0)
        item = pedido.itens.get()
        item.quantidade = 3
        item.save()
        sincronizar_estoque(pedido)
        self.assertEqual(self.estoque(), 5)


class EstoquePeloPainelTests(EstoqueTestBase):
    """Fluxo real: salvar o pedido no painel do Wagtail."""

    def setUp(self):
        super().setUp()
        admin = get_user_model().objects.create_superuser('admin', 'admin@example.com', 'senha')
        self.client.force_login(admin)

    def dados(self, status, quantidade, item=None):
        return {
            'cliente': self.cliente.pk, 'status': status, 'data_venda': '',
            'valor_frete': '0', 'endereco_entrega': '', 'email_cliente': '',
            'itens-TOTAL_FORMS': '1', 'itens-INITIAL_FORMS': '1' if item else '0',
            'itens-MIN_NUM_FORMS': '1', 'itens-MAX_NUM_FORMS': '1000',
            'itens-0-id': str(item.pk) if item else '', 'itens-0-ORDER': '1', 'itens-0-DELETE': '',
            'itens-0-produto': str(self.imagem.pk), 'itens-0-quantidade': str(quantidade),
            'itens-0-preco_unitario': '',
        }

    def test_criar_pedido_pago_no_painel_baixa_e_avisa_sob_encomenda(self):
        resposta = self.client.post(reverse('order:add'), self.dados(Order.PAID, 7), follow=True)

        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(self.estoque(), 0)
        self.assertContains(resposta, 'sob encomenda')

    def test_cancelar_no_painel_devolve(self):
        self.client.post(reverse('order:add'), self.dados(Order.PAID, 2))
        pedido = Order.objects.get()
        self.assertEqual(self.estoque(), 3)

        self.client.post(
            reverse('order:edit', args=[pedido.pk]),
            self.dados(Order.CANCELLED, 2, item=pedido.itens.get()),
        )
        self.assertEqual(self.estoque(), 5)
