import Foundation

struct Family: Decodable, Equatable {
    var id: String
    var name: String
    var createdAt: String?
}

struct Member: Decodable, Identifiable, Equatable {
    var id: String
    var name: String
    var createdAt: String?
}

struct SessionResponse: Decodable {
    var token: String
    var tokenExpiresAt: String?
    var joinCode: String?
    var joinCodeExpiresAt: String?
    var family: Family
    var member: Member
    var members: [Member]
}

struct MeResponse: Decodable {
    var family: Family
    var member: Member
    var members: [Member]
}

struct Insight: Decodable, Equatable {
    var level: String
    var title: String
    var body: String
}

struct Txn: Decodable, Identifiable, Equatable {
    var id: String
    var categoryId: String?
    var categoryName: String?
    var categoryColor: String?
    var categoryIcon: String?
    var memberId: String?
    var memberName: String?
    var merchant: String
    var amountCents: Int
    var kind: String
    var direction: String?
    var occurredOn: String
    var note: String?
    var source: String
    var createdAt: String
}

struct TransactionList: Decodable {
    var transactions: [Txn]
}

struct CategorySpend: Decodable, Identifiable {
    var id: String
    var name: String
    var color: String
    var icon: String
    var spentCents: Int
    var budgetCents: Int
    var defaultBudgetCents: Int
}

struct IncomeEntry: Decodable, Identifiable {
    var id: String
    var memberId: String?
    var memberName: String?
    var label: String
    var month: String
    var expectedCents: Int
    var receivedCents: Int
    var expectedOn: String?
    var receivedOn: String?
}

struct Bill: Decodable, Identifiable {
    var id: String
    var name: String
    var amountCents: Int
    var dueOn: String
    var categoryId: String?
    var categoryName: String?
    var cadence: String
    var paid: Bool
    var notes: String?
}

struct Account: Decodable, Identifiable {
    var id: String
    var name: String
    var institution: String?
    var balanceCents: Int
    var kind: String
}

struct HistoryMonth: Decodable, Identifiable {
    var month: String
    var spentCents: Int
    var budgetCents: Int
    var isCurrent: Bool
    var id: String { month }

    var shortLabel: String {
        let monthNumber = Int(month.suffix(2)) ?? 1
        let letters = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
        let index = min(max(monthNumber - 1, 0), 11)
        return letters[index]
    }
}

struct Trend: Decodable, Identifiable {
    var categoryId: String
    var name: String
    var color: String
    var points: [Int]
    var deltaLabel: String
    var direction: String
    var id: String { categoryId }
}

struct BudgetSnapshot: Decodable {
    var month: String
    var monthLabel: String
    var spentCents: Int
    var budgetCents: Int
    var remainingCents: Int
    var uncategorizedCents: Int
    var incomeReceivedCents: Int
    var incomeExpectedCents: Int
    var incomeFromTransactionsCents: Int
    var projectedLeftoverCents: Int?
    var daysInMonth: Int
    var daysElapsed: Int
    var daysLeft: Int
    var pace: String
    var safeToSpendCents: Int
    var safePerDayCents: Int
    var upcomingBillsCents: Int
    var categories: [CategorySpend]
    var incomeEntries: [IncomeEntry]
    var bills: [Bill]
    var transactions: [Txn]
    var accounts: [Account]
    var history: [HistoryMonth]
    var historyBudgetCents: Int
    var trends: [Trend]
    var insights: [Insight]
    var importCount: Int
}

struct CategoryRecord: Decodable, Identifiable {
    var id: String
    var name: String
    var color: String
    var icon: String
    var defaultBudgetCents: Int
    var sortOrder: Int
}

struct CategoryList: Decodable {
    var categories: [CategoryRecord]
}

struct ImportResult: Decodable {
    var imported: Int
    var skipped: Int
    var createdCategories: Int
}

struct SuggestResult: Decodable {
    var message: String
}

struct JoinCodeResult: Decodable {
    var joinCode: String
    var joinCodeExpiresAt: String
}

struct JSONAck: Decodable {}
