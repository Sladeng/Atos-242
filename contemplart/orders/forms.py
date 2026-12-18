from wagtail.admin.forms import WagtailAdminModelForm

from .services import recalcular_total, sincronizar_estoque


class PedidoForm(WagtailAdminModelForm):
    def save(self, commit=True):
        pedido = self.instance
        if not pedido.email_cliente and pedido.cliente_id:
            pedido.email_cliente = pedido.cliente.email
        pedido = super().save(commit=commit)
        # Itens que ficaram sob encomenda; a view avisa o usuário.
        self.itens_sob_encomenda = []
        if commit:
            recalcular_total(pedido)
            self.itens_sob_encomenda = sincronizar_estoque(pedido)
        return pedido
