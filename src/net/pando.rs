use std::net::{IpAddr, Ipv4Addr, ToSocketAddrs};
use std::sync::atomic::{AtomicU64, Ordering};
use std::thread;

const PANDO_HOST: &str = "pandoproject.net";
const SMASH_AUTH_HOST: &str = "g23380901-lp1.s.n.srv.nintendo.net";
const AUTH_PORT: u16 = 443;

// The low bit records a verified redirect. The remaining bits identify the
// current menu session so a late DNS result cannot enable a later session.
static REDIRECT_STATE: AtomicU64 = AtomicU64::new(0);

pub fn reset() {
    REDIRECT_STATE
        .fetch_update(Ordering::AcqRel, Ordering::Acquire, |state| {
            Some((state & !1).wrapping_add(2))
        })
        .ok();
}

pub fn is_redirect_active() -> bool {
    REDIRECT_STATE.load(Ordering::Acquire) & 1 != 0
}

pub fn check_redirect() {
    reset();
    let session = REDIRECT_STATE.load(Ordering::Acquire);

    // DNS may block. Keep it off Smash's UI and gameplay threads.
    if let Err(error) = thread::Builder::new()
        .name("pando-dns-check".into())
        .stack_size(0x20000)
        .spawn(move || {
            let result = resolve_ipv4(PANDO_HOST).and_then(|pando_addresses| {
                resolve_ipv4(SMASH_AUTH_HOST).map(|game_addresses| {
                    redirects_to_pando(&pando_addresses, &game_addresses)
                })
            });

            match result {
                Ok(true) => {
                    if REDIRECT_STATE
                        .compare_exchange(session, session | 1, Ordering::AcqRel, Ordering::Acquire)
                        .is_ok()
                    {
                        println!("[Pando] Smash online redirect verified");
                    }
                }
                Ok(false) => println!("[Pando] Smash auth does not resolve to Pando"),
                Err(error) => println!("[Pando] Online redirect check failed: {}", error),
            }
        })
    {
        println!("[Pando] Could not start online redirect check: {}", error);
    }
}

fn resolve_ipv4(host: &str) -> std::io::Result<Vec<Ipv4Addr>> {
    let addresses = (host, AUTH_PORT).to_socket_addrs()?;
    Ok(addresses
        .filter_map(|address| match address.ip() {
            IpAddr::V4(ip) => Some(ip),
            IpAddr::V6(_) => None,
        })
        .collect())
}

fn redirects_to_pando(pando_addresses: &[Ipv4Addr], game_addresses: &[Ipv4Addr]) -> bool {
    !game_addresses.is_empty()
        && game_addresses.iter().all(|address| {
            !address.is_loopback()
                && !address.is_unspecified()
                && pando_addresses.contains(address)
        })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_only_addresses_resolved_for_pando() {
        let pando = [Ipv4Addr::new(192, 0, 2, 10), Ipv4Addr::new(192, 0, 2, 11)];
        let other = Ipv4Addr::new(198, 51, 100, 20);

        assert!(redirects_to_pando(&pando, &[pando[1]]));
        assert!(!redirects_to_pando(&pando, &[other]));
        assert!(!redirects_to_pando(&pando, &[pando[0], other]));
        assert!(!redirects_to_pando(&pando, &[]));
        assert!(!redirects_to_pando(&[], &pando));
        assert!(!redirects_to_pando(&[Ipv4Addr::LOCALHOST], &[Ipv4Addr::LOCALHOST]));
    }
}
