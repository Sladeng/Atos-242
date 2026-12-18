"""Cálculos do dashboard financeiro (somente leitura — RULES.md → Financeiro).

"Vencida" é calculado na hora: conta `pending` com vencimento no passado
conta como `overdue`, sem job assíncrono. Contas já marcadas manualmente
como `overdue` também entram.
"""
from django.db.models import Q, Sum
from django.utils import timezone

from .models import AccountPayable, AccountReceivable

# Quem vê o dashboard (e os totais financeiros na home do painel).
PERMISSOES_DASHBOARD = ('finance.view_accountreceivable', 'finance.view_accountpayable')


def _soma(qs):
    return qs.aggregate(t=Sum('valor'))['t'] or 0


def _vencidas(qs, status_pendente, status_vencido, hoje):
    return qs.filter(
        Q(status=status_vencido) | Q(status=status_pendente, data_vencimento__lt=hoje)
    )


def contas_a_pagar_vencidas(hoje=None):
    hoje = hoje or timezone.localdate()
    return _vencidas(AccountPayable.objects.all(), AccountPayable.PENDING, AccountPayable.OVERDUE, hoje)


def contas_a_receber_vencidas(hoje=None):
    hoje = hoje or timezone.localdate()
    return _vencidas(
        AccountReceivable.objects.all(), AccountReceivable.PENDING, AccountReceivable.OVERDUE, hoje
    )


def status_efetivo(conta, hoje=None):
    """Status exibido: `pending` vencida aparece como `overdue`."""
    hoje = hoje or timezone.localdate()
    if conta.status == conta.PENDING and conta.data_vencimento < hoje:
        return conta.OVERDUE
    return conta.status


def resumo_financeiro(hoje=None):
    """Totais do dashboard: a receber, a pagar, receita do mês e vencidas.

    Receita do mês = contas a receber recebidas com vencimento no mês. Para
    pedidos pagos o vencimento é a data da venda (signal em `signals.py`) ou
    do pagamento (`importar_dados`), então a receita cai no mês certo mesmo
    para vendas importadas, cujo `recebido_em` pode ser vazio ou a data do
    registro.
    """
    hoje = hoje or timezone.localdate()

    a_receber = AccountReceivable.objects.exclude(status=AccountReceivable.RECEIVED)
    a_pagar = AccountPayable.objects.exclude(status=AccountPayable.PAID)
    recebidas_mes = AccountReceivable.objects.filter(
        status=AccountReceivable.RECEIVED,
        data_vencimento__year=hoje.year,
        data_vencimento__month=hoje.month,
    )
    pagar_vencidas = contas_a_pagar_vencidas(hoje)
    receber_vencidas = contas_a_receber_vencidas(hoje)

    return {
        'hoje': hoje,
        'total_a_receber': _soma(a_receber),
        'total_a_pagar': _soma(a_pagar),
        'receita_mes': _soma(recebidas_mes),
        'pagar_vencidas': pagar_vencidas.count(),
        'valor_pagar_vencido': _soma(pagar_vencidas),
        'receber_vencidas': receber_vencidas.count(),
        'valor_receber_vencido': _soma(receber_vencidas),
        'lista_pagar_vencidas': list(pagar_vencidas.order_by('data_vencimento')[:10]),
        'lista_receber_vencidas': list(receber_vencidas.order_by('data_vencimento')[:10]),
    }
