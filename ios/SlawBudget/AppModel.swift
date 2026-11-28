import Foundation

@MainActor
final class AppModel: ObservableObject {
    enum Phase {
        case loading
        case signedOut
        case ready
    }

    @Published var phase: Phase = .loading
    @Published var serverURL: String
    @Published var family: Family?
    @Published var member: Member?
    @Published var members: [Member] = []
    @Published var budget: BudgetSnapshot?
    @Published var budgetMonth: String
    @Published var lastSynced: Date?
    @Published var banner: String?

    let api = APIClient()
    var token: String?
    var poll: Timer?
    private var refreshTask: Task<Void, Never>?

    init() {
        let stored = UserDefaults.standard.string(forKey: "serverURL")
        let url = (stored?.isEmpty == false ? stored! : AppConfig.defaultServer)
        serverURL = url
        api.baseURL = url
        budgetMonth = Dates.monthKey()
    }

    func bootstrap() async {
        api.baseURL = serverURL
        if let saved = KeychainStore.read(), !saved.isEmpty {
            token = saved
            api.token = saved
            await refreshAll()
            if token != nil {
                phase = .ready
                startPolling()
            }
        } else {
            phase = .signedOut
        }
    }

    func createFamily(name: String, familyName: String) async throws -> String {
        api.baseURL = normalized(serverURL)
        let session: SessionResponse = try await api.post(
            "/v1/families",
            body: CreateFamilyBody(name: name, familyName: familyName)
        )
        store(session)
        return session.joinCode ?? ""
    }

    func join(name: String, code: String) async throws {
        api.baseURL = normalized(serverURL)
        let session: SessionResponse = try await api.post(
            "/v1/families/join",
            body: JoinBody(code: code, name: name)
        )
        store(session)
        phase = .ready
        startPolling()
        await refreshAll()
    }

    func finishOnboarding() async {
        phase = .ready
        startPolling()
        await refreshAll()
    }

    func signOut() {
        let oldToken = token
        let root = api.baseURL
        token = nil
        api.token = nil
        KeychainStore.clear()
        stopPolling()
        clearData()
        phase = .signedOut
        if let oldToken {
            Task {
                let client = APIClient()
                client.baseURL = root
                client.token = oldToken
                let _: JSONAck? = try? await client.post("/v1/logout")
            }
        }
    }

    func updateServer(_ url: String) {
        let next = normalized(url)
        guard next != serverURL else { return }
        signOut()
        serverURL = next
        UserDefaults.standard.set(next, forKey: "serverURL")
        api.baseURL = next
        banner = "Server changed. Sign in on this server."
    }

    func saveProfile(name: String, budgetName: String) async {
        do {
            let me: MeResponse = try await api.patch("/v1/me", body: NameBody(name: name))
            apply(me)
            let family: MeResponse = try await api.patch("/v1/family", body: NameBody(name: budgetName))
            apply(family)
            banner = "Saved."
            await refreshAll(silent: true)
        } catch {
            handle(error)
        }
    }

    func newJoinCode() async -> String? {
        do {
            let result: JoinCodeResult = try await api.post("/v1/join-codes")
            return result.joinCode
        } catch {
            handle(error)
            return nil
        }
    }

    /// SwiftUI cancels a `.refreshable` task when the screen redraws, so the work runs in its own task.
    func pullToRefresh() async {
        await Task { await self.refreshAll() }.value
    }

    func refreshAll(silent: Bool = false) async {
        while let running = refreshTask {
            await running.value
        }
        let task = Task { await self.performRefresh(silent: silent) }
        refreshTask = task
        await task.value
        if refreshTask == task { refreshTask = nil }
    }

    private func performRefresh(silent: Bool) async {
        do {
            let today = Dates.isoDay(Date())
            let month = budgetMonth
            let api = self.api
            async let meCall: MeResponse = api.get("/v1/me")
            async let budgetCall: BudgetSnapshot = api.get("/v1/budget?month=\(month)&today=\(today)")
            let (me, budgetData) = try await (meCall, budgetCall)
            apply(me)
            if month == budgetMonth { budget = budgetData }
            lastSynced = Date()
            banner = nil
        } catch {
            if error.isCancellation { return }
            if silent {
                if let apiError = error as? APIError, apiError.unauthorized { handle(error) }
            } else {
                handle(error)
            }
        }
    }

    func loadBudget() async {
        do {
            let today = Dates.isoDay(Date())
            budget = try await api.get("/v1/budget?month=\(budgetMonth)&today=\(today)")
            lastSynced = Date()
        } catch {
            handle(error)
        }
    }

    func shiftMonth(_ delta: Int) async {
        budgetMonth = Dates.shiftMonth(budgetMonth, by: delta)
        await loadBudget()
    }

    func suggestBudgets() async {
        do {
            let result: SuggestResult = try await api.post(
                "/v1/budget/suggest",
                body: SuggestBody(month: budgetMonth, apply: true, today: Dates.isoDay(Date()))
            )
            banner = result.message
            await refreshAll(silent: true)
        } catch {
            handle(error)
        }
    }

    func importRows(_ rows: [ImportRowBody]) async -> ImportResult? {
        do {
            let result: ImportResult = try await api.post("/v1/transactions/import", body: ImportBody(rows: rows))
            banner = "Imported \(result.imported). Skipped \(result.skipped) duplicates."
            await refreshAll(silent: true)
            return result
        } catch {
            handle(error)
            return nil
        }
    }
}
