from decimal import Decimal

from django.db import transaction
from django.db.models import F

from contemplart.accounts.models import Customer
from contemplart.catalog.models import Product


def preco_efetivo(produto, cliente):
    """Preço de um produto para um cliente (DATA_MODEL.md → Regras derivadas).

    Variações (`ProductVariant.preco_personalizado`) ainda não existem.
    """
    if cliente.tipo_cliente == Customer.WHOLESALE and produto.preco_atacado is not None:
        return produto.preco_atacado
    return produto.preco


def recalcular_total(pedido):
    """Total = soma dos itens + frete. Pedido sem itens mantém o total atual."""
    itens = list(pedido.itens.all())
    if not itens:
        return pedido.total
    total = sum((item.subtotal for item in itens), Decimal('0')) + (pedido.valor_frete or 0)
    if total != pedido.total:
        pedido.total = total
        pedido.save(update_fields=['total'])
    return total


def devolver_estoque(item, produto_id=None):
    """Devolve ao produto as unidades que o item tinha baixado do estoque.

    Zera o controle do item (`quantidade_baixada = None`) sem salvar — quem
    chama decide se salva. `produto_id` serve para quando o item trocou de
    produto: devolve para o produto antigo.
    """
    if not item.quantidade_baixada:
        item.quantidade_baixada = None
        return
    Product.objects.filter(pk=produto_id or item.produto_id).update(
        quantidade_estoque=F('quantidade_estoque') + item.quantidade_baixada
    )
    item.quantidade_baixada = None


@transaction.atomic
def sincronizar_estoque(pedido):
    """Acerta o estoque dos produtos físicos conforme o status do pedido.

    Regras (RULES.md → Estoque):
    - pedido pago (`paid`/`shipped`/`completed`) baixa o estoque de cada item
      ainda não processado;
    - falta de estoque não bloqueia: a parte que falta é sob encomenda e o
      estoque para em 0, nunca fica negativo;
    - pedido que sai de pago (cancelado ou de volta a pendente) devolve o
      que tinha baixado.
    Idempotente: chamar de novo não baixa duas vezes. Retorna os itens que
    ficaram (total ou parcialmente) sob encomenda.
    """
    pago = pedido.status in pedido.STATUS_PAGOS
    sob_encomenda = []
    for item in pedido.itens.select_related('produto'):
        if not pago:
            if item.quantidade_baixada is not None:
                devolver_estoque(item)
                item.save(update_fields=['quantidade_baixada'])
            continue
        if item.quantidade_baixada is not None:
            if item.quantidade_baixada < item.quantidade:
                sob_encomenda.append(item)
            continue
        # Trava a linha do produto: dois pedidos pagos ao mesmo tempo não
        # podem ler o mesmo estoque.
        produto = Product.objects.select_for_update().get(pk=item.produto_id)
        if produto.tipo_produto != Product.PHYSICAL or produto.quantidade_estoque is None:
            item.quantidade_baixada = 0  # digital ou estoque não controlado
        else:
            item.quantidade_baixada = min(produto.quantidade_estoque, item.quantidade)
            Product.objects.filter(pk=produto.pk).update(
                quantidade_estoque=F('quantidade_estoque') - item.quantidade_baixada
            )
            if item.quantidade_baixada < item.quantidade:
                sob_encomenda.append(item)
        item.save(update_fields=['quantidade_baixada'])
    return sob_encomenda
