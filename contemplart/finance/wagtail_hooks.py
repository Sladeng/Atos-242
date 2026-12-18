from django.core.exceptions import PermissionDenied
from django.urls import path
from django.views.generic import TemplateView
from wagtail import hooks
from wagtail.admin.menu import MenuItem
from wagtail.admin.panels import FieldPanel, FieldRowPanel
from wagtail.admin.views.generic.base import WagtailAdminTemplateMixin
from wagtail.admin.viewsets.base import ViewSet, ViewSetGroup
from wagtail.admin.viewsets.model import ModelViewSet

from .models import AccountPayable, AccountReceivable
from .services import PERMISSOES_DASHBOARD, resumo_financeiro


class DashboardFinanceiroView(WagtailAdminTemplateMixin, TemplateView):
    """Dashboard financeiro — somente leitura (RULES.md → Financeiro).

    Não tem formulário: valores se editam nas telas de Conta a Pagar/Receber.
    """

    template_name = 'finance/dashboard.html'
    page_title = 'Dashboard financeiro'
    header_icon = 'doc-full'
    http_method_names = ['get', 'head', 'options']

    def dispatch(self, request, *args, **kwargs):
        if not request.user.has_perms(PERMISSOES_DASHBOARD):
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)

    def get_breadcrumbs_items(self):
        return self.breadcrumbs_items + [{'url': '', 'label': self.page_title}]

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto.update(resumo_financeiro())
        return contexto


class MenuItemComPermissao(MenuItem):
    def is_shown(self, request):
        return request.user.has_perms(PERMISSOES_DASHBOARD)


class DashboardFinanceiroViewSet(ViewSet):
    name = 'financeiro'
    icon = 'doc-full'
    menu_label = 'Dashboard'
    menu_item_class = MenuItemComPermissao

    def get_urlpatterns(self):
        return [path('', DashboardFinanceiroView.as_view(), name='dashboard')]


class AccountReceivableViewSet(ModelViewSet):
    model = AccountReceivable
    icon = 'success'
    menu_label = 'Contas a receber'
    list_display = ['descricao', 'valor', 'data_vencimento', 'status', 'recebido_em']
    list_filter = ['status']
    search_fields = ['descricao']
    search_backend_name = None
    panels = [
        FieldPanel('descricao'),
        FieldRowPanel([FieldPanel('valor'), FieldPanel('data_vencimento')]),
        FieldRowPanel([FieldPanel('status'), FieldPanel('recebido_em')]),
        FieldPanel('pedido', read_only=True),
    ]


class AccountPayableViewSet(ModelViewSet):
    model = AccountPayable
    icon = 'warning'
    menu_label = 'Contas a pagar'
    list_display = ['descricao', 'categoria', 'valor', 'data_vencimento', 'status']
    list_filter = ['status', 'categoria']
    search_fields = ['descricao']
    search_backend_name = None
    panels = [
        FieldRowPanel([FieldPanel('descricao'), FieldPanel('categoria')]),
        FieldRowPanel([FieldPanel('valor'), FieldPanel('data_vencimento')]),
        FieldRowPanel([FieldPanel('status'), FieldPanel('pago_em')]),
    ]


class FinanceiroGroup(ViewSetGroup):
    menu_label = 'Financeiro'
    menu_icon = 'doc-full'
    menu_order = 120
    items = (DashboardFinanceiroViewSet, AccountReceivableViewSet, AccountPayableViewSet)


@hooks.register('register_admin_viewset')
def registrar_financeiro():
    return FinanceiroGroup()
