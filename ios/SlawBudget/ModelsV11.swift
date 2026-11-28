import Foundation

struct ImportPreview: Decodable {
    var importId: String
    var filename: String
    var columns: [String]
    var sample: [[String]]
    var rowCount: Int
    var suggested: ImportSuggestion
}

struct ImportSuggestion: Decodable {
    var dateColumn: Int
    var descriptionColumn: Int
    var amountColumn: Int?
    var debitColumn: Int?
    var creditColumn: Int?
}

struct ImportCommitResult: Decodable {
    var imported: Int
    var skipped: Int
    var categorized: Int
}

struct OrderBody: Encodable {
    var ids: [String]
}

struct TransactionRule: Decodable, Identifiable {
    var id: String
    var pattern: String
    var kind: String
    var flowDirection: String
    var categoryId: String?
    var categoryName: String?
}

struct TransactionRuleList: Decodable {
    var rules: [TransactionRule]
}

struct TransactionRuleBody: Encodable {
    var pattern: String
    var kind: String
    var flowDirection: String
    var categoryId: String?
}

struct TransactionRulePatchBody: Encodable {
    var pattern: String?
    var kind: String?
    var flowDirection: String?
    var categoryId: String?
}

struct RuleMutationResult: Decodable {
    var id: String?
    var updatedTransactions: Int?
}

struct RulePreview: Decodable {
    var pattern: String
    var flowDirection: String
    var kind: String?
    var matchingTransactions: Int
}

struct ImportCommitBody: Encodable {
    var dateColumn: Int
    var descriptionColumn: Int
    var amountColumn: Int?
    var debitColumn: Int?
    var creditColumn: Int?
    var flipSigns: Bool
    var hasHeader: Bool
}

struct SimpleFINStatus: Decodable {
    var connected: Bool
    var encryptionConfigured: Bool
    var lastSyncedAt: String?
    var lastError: String?
}

struct SimpleFINConnectBody: Encodable {
    var setupToken: String
}

struct SimpleFINConnectResult: Decodable {
    var connected: Bool
    var message: String
}

struct SimpleFINSyncResult: Decodable {
    var ok: Bool
    var imported: Int
    var skipped: Int
    var lastSyncedAt: String?
}

struct CreatedId: Decodable {
    var id: String?
    var ok: Bool?
}
