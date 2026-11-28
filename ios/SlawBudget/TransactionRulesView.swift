import SwiftUI

struct TransactionRulesView: View {
    @EnvironmentObject private var app: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var rules: [TransactionRule] = []
    @State private var editingRule: TransactionRule?
    @State private var addRule = false
    @State private var error: String?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    Text("Match text in the merchant or description. More-specific patterns win. Saving a rule also re-sorts every transaction that already matches.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Rules") {
                    if rules.isEmpty {
                        Text("No rules yet. Unmatched deposits remain income by default.")
                            .foregroundStyle(.secondary)
                    }
                    ForEach(rules) { rule in
                        Button { editingRule = rule } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                Text(rule.pattern)
                                    .font(.body.weight(.semibold))
                                    .foregroundStyle(.primary)
                                Text(summary(rule))
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .swipeActions {
                            Button(role: .destructive) { Task { await delete(rule) } } label: {
                                Label("Delete", systemImage: "trash")
                            }
                        }
                    }
                }

                if let error {
                    Section { Text(error).font(.footnote).foregroundStyle(.red) }
                }
            }
            .listStyle(.insetGrouped)
            .navigationTitle("Transaction rules")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Done") { dismiss() }
                }
                ToolbarItem(placement: .primaryAction) {
                    Button { addRule = true } label: { Image(systemName: "plus") }
                        .accessibilityLabel("Add transaction rule")
                }
            }
            .task { await load() }
            .sheet(isPresented: $addRule) {
                TransactionRuleEditor(existing: nil) { await load() }
            }
            .sheet(item: $editingRule) { rule in
                TransactionRuleEditor(existing: rule) { await load() }
            }
        }
    }

    private func summary(_ rule: TransactionRule) -> String {
        let direction = rule.flowDirection == "any" ? "Any direction" : rule.flowDirection.capitalized
        let category = rule.categoryName.map { " · \($0)" } ?? ""
        return "\(rule.kind.capitalized) · \(direction)\(category)"
    }

    private func load() async {
        do {
            let response: TransactionRuleList = try await app.api.get("/v1/transaction-rules")
            rules = response.rules
            error = nil
        } catch {
            self.error = error.localizedDescription
        }
    }

    private func delete(_ rule: TransactionRule) async {
        do {
            let _: JSONAck = try await app.api.delete("/v1/transaction-rules/\(rule.id)")
            await load()
            await app.refreshAll(silent: true)
        } catch {
            self.error = error.localizedDescription
        }
    }
}
