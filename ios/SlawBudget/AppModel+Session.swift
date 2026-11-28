import Foundation

extension AppModel {
    func store(_ session: SessionResponse) {
        token = session.token
        api.token = session.token
        KeychainStore.save(session.token)
        let url = normalized(serverURL)
        serverURL = url
        api.baseURL = url
        UserDefaults.standard.set(url, forKey: "serverURL")
        family = session.family
        member = session.member
        members = session.members
    }

    func apply(_ me: MeResponse) {
        family = me.family
        member = me.member
        members = me.members
    }

    func clearData() {
        family = nil
        member = nil
        members = []
        budget = nil
        lastSynced = nil
    }

    func report(_ error: Error) {
        handle(error)
    }

    func handle(_ error: Error) {
        if error.isCancellation { return }
        if let apiError = error as? APIError, apiError.unauthorized {
            signOut()
            banner = apiError.message
            return
        }
        banner = (error as? LocalizedError)?.errorDescription ?? "Something went wrong."
    }

    func normalized(_ url: String) -> String {
        var value = url.trimmingCharacters(in: .whitespacesAndNewlines)
        while value.hasSuffix("/") { value.removeLast() }
        if !value.contains("://") { value = "https://" + value }
        return value
    }

    func startPolling() {
        stopPolling()
        poll = Timer.scheduledTimer(withTimeInterval: 45, repeats: true) { [weak self] _ in
            Task { @MainActor in
                await self?.refreshAll(silent: true)
            }
        }
    }

    func stopPolling() {
        poll?.invalidate()
        poll = nil
    }
}
