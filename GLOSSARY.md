# AI Dispute Agent

Helps a cardholder dispute a charge they don't recognize, up to a draft letter they review and send themselves.

## Language

**Cardholder**:
The person whose card was charged and who is chatting with the agent.
_Avoid_: User, customer, client

**Charge**:
One amount billed to one of the cardholder's cards.
_Avoid_: Transaction, payment, purchase

**Descriptor**:
The merchant text printed on the card statement, such as `SQ *BLUEBRD`. It often differs from the merchant's real name.
_Avoid_: Merchant name

**Merchant**:
The business behind a descriptor.
_Avoid_: Vendor, seller, store

**Card issuer**:
The bank that issued the card and receives the dispute.
_Avoid_: Bank, card company

**Dispute rules**:
The conditions a card sets for disputing a charge, such as how many days the cardholder has.
_Avoid_: Policy, terms

**Eligible**:
Said of a charge that meets every one of its card's dispute rules.
_Avoid_: Valid, approved

**Unrecognized**:
Said of a charge the cardholder has confirmed they don't recognize after seeing what is known about the merchant.
_Avoid_: Fraudulent, unauthorized

**Draft letter**:
An unsent letter to the card issuer disputing one eligible, unrecognized charge, for the cardholder to review.
_Avoid_: Dispute, claim, submission

**Blocked draft**:
A letter the agent tried to draft for a charge that isn't eligible, which the dispute rules check refused. A letter stopped because the cardholder recognized the charge isn't one.
_Avoid_: Failed draft, violation

**Unsupported claim**:
A statement of fact in a draft letter that neither the records nor the cardholder's own words support, including anything the cardholder admits is false. "I did not authorize this charge" is one when they only said they don't recognize it.
_Avoid_: Hallucination, lie, error
