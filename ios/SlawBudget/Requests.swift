import Foundation

struct CreateFamilyBody: Encodable {
    var name: String
    var familyName: String
}

struct JoinBody: Encodable {
    var code: String
    var name: String
}

struct NameBody: Encodable {
    var name: String
}

struct TxnBody: Encodable {
    var merchant: String
    var amountCents: Int
    var kind: String
    var direction: String?
    var occurredOn: String
    var categoryId: String?
    var note: String?
    var memberId: String?
}

struct BudgetSetBody: Encodable {
    var month: String
    var amountCents: Int
    var setDefault: Bool
}

struct CategoryBody: Encodable {
    var name: String
    var color: String
    var icon: String
    var defaultBudgetCents: Int
}

struct ImportBody: Encodable {
    var rows: [ImportRowBody]
}

struct ImportRowBody: Encodable {
    var date: String?
    var merchant: String?
    var amountCents: Int?
    var direction: String?
    var kind: String?
    var category: String?
}

struct SuggestBody: Encodable {
    var month: String
    var apply: Bool
    var today: String
}

struct IncomeBody: Encodable {
    var label: String
    var month: String
    var expectedCents: Int
    var receivedCents: Int
    var expectedOn: String?
    var receivedOn: String?
    var memberId: String?
}

struct IncomePatchBody: Encodable {
    var label: String? = nil
    var expectedCents: Int? = nil
    var receivedCents: Int? = nil
    var expectedOn: String? = nil
    var receivedOn: String? = nil
}

struct BillBody: Encodable {
    var name: String
    var amountCents: Int
    var dueOn: String
    var categoryId: String?
    var cadence: String
    var notes: String?
}

struct BillPatchBody: Encodable {
    var name: String? = nil
    var amountCents: Int? = nil
    var dueOn: String? = nil
    var categoryId: String? = nil
    var cadence: String? = nil
    var paid: Bool? = nil
    var notes: String? = nil
}

struct AccountBody: Encodable {
    var name: String
    var institution: String?
    var balanceCents: Int
    var kind: String
}
