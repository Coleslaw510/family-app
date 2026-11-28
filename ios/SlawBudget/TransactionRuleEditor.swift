import SwiftUI

struct TransactionRuleEditor: View {
    @EnvironmentObject private var app: AppModel
    @Environment(\.dismiss) private var dismiss
    var existing: TransactionRule?
    var initialPattern = ""
    var initialKind = "expense"
    var initialCategoryId: String?
    var onSaved: () async -> Void = {}

    @State private var pattern = ""
    @State private var kind = "expense"
    @State private var flowDirection = "outflow"
    @State private var categoryId = ""
    @State private var working = false
    @State private var error: String?
    @State private var matches: Int?

    private var categories: [CategorySpend] { app.budget?.categories ?? [] }

    var body: some View {
        NavigationStack {
            Form {
                Section("Match") {
                    TextField("Merchant contains…", text: $pattern)
                        .textInputAutocapitalization(.words)
                    Picker("Flow", selection: $flowDirection) {
                        Text("Money out").tag("outflow")
                        Text("Money in").tag("inflow")
                        Text("Any direction").tag("any")
                    }
                }
                Section("Classify as") {
                    Picker("Type", selection: $kind) {
                        Text("Expense").tag("expense")
                        Text("Income").tag("income")
                        Text("Transfer").tag("transfer")
                    }
                    if kind == "expense" {
                        Picker("Category", selection: $categoryId) {
                            Text("Choose a category").tag("")
                            ForEach(categories) { category in
                                Text(category.name).tag(category.id)
                            }
                        }
                    } else if kind == "transfer" {
                        Text("Transfers stay in the ledger but do not count as spending or income.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    } else {
                        Text("Income is not assigned an expense category. Irregular deposits do not need a planned income entry.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                Section {
                    if let matches {
                        Text(matches == 1 ? "1 existing transaction matches. It will be re-sorted now." : "\(matches) existing transactions match. They will be re-sorted now.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    } else {
                        Text("Every existing transaction that matches will be re-sorted when you save.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                    }
                }
                if let error {
                    Section { Text(error).font(.footnote).foregroundStyle(.red) }
                }
            }
            .navigationTitle(existing == nil ? "New rule" : "Edit rule")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    Button(working ? "Saving…" : "Save") { Task { await save() } }
                        .disabled(working)
                }
            }
            .onAppear(perform: loadExisting)
            .onChange(of: kind) { newKind in
                switch newKind {
                case "income": flowDirection = "inflow"
                case "transfer": flowDirection = "any"
                default: flowDirection = "outflow"
                }
            }
            .task(id: "\(pattern)|\(kind)|\(flowDirection)") { await preview() }
        }
    }

    private func loadExisting() {
        if let existing {
            pattern = existing.pattern
            kind = existing.kind
            flowDirection = existing.flowDirection
            categoryId = existing.categoryId ?? ""
        } else {
            pattern = initialPattern
            kind = initialKind
            categoryId = initialCategoryId ?? ""
            flowDirection = initialKind == "income" ? "inflow" : (initialKind == "transfer" ? "any" : "outflow")
        }
    }

    private func preview() async {
        let clean = pattern.trimmingCharacters(in: .whitespacesAndNewlines)
        guard clean.count >= 2 else { matches = nil; return }
        try? await Task.sleep(nanoseconds: 350_000_000)
        guard !Task.isCancelled else { return }
        let path = "/v1/transaction-rules/preview?pattern=\(urlEncoded(clean))&flow_direction=\(flowDirection)&kind=\(kind)"
        guard let result: RulePreview = try? await app.api.get(path) else { return }
        if !Task.isCancelled { matches = result.matchingTransactions }
    }

    private func save() async {
        let cleanPattern = pattern.trimmingCharacters(in: .whitespacesAndNewlines)
        guard cleanPattern.count >= 2 else { error = "Use at least two characters for a match."; return }
        guard kind != "expense" || !categoryId.isEmpty else { error = "Choose a category for expense rules."; return }
        working = true
        defer { working = false }
        do {
            let changed: RuleMutationResult
            if let existing {
                let patch = TransactionRulePatchBody(
                    pattern: cleanPattern,
                    kind: kind,
                    flowDirection: flowDirection,
                    categoryId: kind == "expense" ? categoryId : nil
                )
                changed = try await app.api.patch("/v1/transaction-rules/\(existing.id)", body: patch)
            } else {
                let body = TransactionRuleBody(
                    pattern: cleanPattern,
                    kind: kind,
                    flowDirection: flowDirection,
                    categoryId: kind == "expense" ? categoryId : nil
                )
                changed = try await app.api.post("/v1/transaction-rules", body: body)
            }
            let count = changed.updatedTransactions ?? 0
            await onSaved()
            await app.refreshAll(silent: true)
            app.banner = count == 1 ? "Rule saved. Re-sorted 1 transaction." : "Rule saved. Re-sorted \(count) transactions."
            dismiss()
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func urlEncoded(_ value: String) -> String {
        value.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? value
    }
}
