# RULES — Regras de negócio (Contemplart)

Regras que não são óbvias a partir do código e devem ser respeitadas em qualquer implementação.

## Produtos
- Produto digital nunca tem frete calculado, mesmo se estiver no mesmo carrinho de um produto físico.
- Estoque físico nunca fica negativo.

## Estoque (decisão de 2026-12-18)
- O pedido dá baixa no estoque dos produtos físicos quando passa a pago (`paid`, ou já entra como `shipped`/`completed`). Pedido `pending` não reserva estoque. Implementado em `orders.services.sincronizar_estoque`, chamado ao salvar o pedido no painel.
- **Venda sob encomenda é permitida**: se o pedido pede mais do que há (inclusive estoque 0), o pedido é aceito, o estoque para em 0 e o restante fica sob encomenda. O painel avisa quais itens ficaram sob encomenda.
- Pedido que sai de pago (`cancelled`, ou volta a `pending`) devolve ao estoque exatamente o que tinha baixado (não as unidades sob encomenda).
- Editar item de pedido já pago: mudar quantidade ou produto devolve a baixa antiga e baixa de novo; remover o item devolve.
- Produto digital e produto físico sem estoque controlado (`quantidade_estoque` vazio) nunca mexem em estoque.
- Vendas históricas (importadas pela planilha ou já pagas antes desta regra) não dão baixa: o estoque cadastrado já é o atual.

## Checkout / Pedido
- Um pedido pode misturar itens físicos e digitais.
- Frete só é calculado sobre o subtotal dos itens físicos.
- Pedido nunca muda para `paid` no clique de "finalizar compra" do cliente.
- **v1 (decisão de 2026-10-30): sem pagamento online.** O pedido da loja entra como `pending`; o pagamento (Pix, boleto etc.) é combinado fora do site e a equipe marca o pedido como `paid` manualmente no painel. Quando o Stripe entrar (Fase 6), `paid` passa a vir só do webhook.

## Entrega digital
- Link de download só é gerado após `Order.status == 'paid'`.
- Link expira em N dias (default 7) a partir da geração.
- Link tem limite de downloads (default 5); após o limite, bloqueado.
- Nunca expor a URL real do arquivo no S3 — sempre via URL assinada temporária.

## Layout / Conteúdo
- Qualquer texto, banner ou ordem de seção editável pelo Wagtail — não deve haver conteúdo de marketing hardcoded no template que exija deploy para mudar.
- Alterações de layout não devem exigir migração de banco (usar campos de conteúdo genéricos do Wagtail, não models rígidos).

## Contas de cliente
- Checkout exige conta (`Customer`) — não há checkout como convidado no v1.
- `Customer.customer_type` define `retail` ou `wholesale`; controla o preço aplicado no carrinho (ver DATA_MODEL.md).

## Atacado (canal incluído no v1)
- Cliente `wholesale` recebe `product.wholesale_price` quando preenchido; se `wholesale_price` for null, usa `product.price` normalmente (sem desconto automático).
- Aprovar/definir `customer_type == 'wholesale'` é uma ação administrativa (admin define manualmente quem é atacadista) — não há auto-cadastro como atacadista no v1.
- Regras de frete e entrega digital valem igualmente para clientes `retail` e `wholesale` (não há tratamento especial de frete por tipo de cliente no v1).

## Frete
- Cálculo de frete no v1 é manual/fixo (sem integração automática com Correios/Melhor Envio) — ver ARCHITECTURE.md/PRD.md.

## CRM
- Todo cliente de atacado (`customer_type == wholesale`) deve ter ao menos um registro de `Interaction` antes de virar `Order` — histórico mínimo de negociação.

## Financeiro
- Toda venda paga no site gera `AccountReceivable` automaticamente (signal em `finance/signals.py`, uma por pedido; editar o pedido só atualiza o valor) — nunca lançar manualmente uma receita que já existe como `Order` pago (evitar duplicidade).
- `AccountPayable` com `data_vencimento` no passado e `status == pending` deve aparecer como `overdue` no dashboard (calculado, não é preciso job assíncrono no MVP). Vale também para `AccountReceivable`. Vencer hoje ainda não é vencida. Contas marcadas à mão como `overdue` também contam.
- "Receita do mês" no dashboard = contas a receber `received` com `data_vencimento` no mês corrente (para pedido pago, é a data da venda/pagamento) — inclui receitas de atacado lançadas à mão.
- Dashboard financeiro é somente leitura — nenhuma tela de dashboard deve permitir editar valores diretamente; edição sempre pelas telas de Conta a Pagar/Receber.
