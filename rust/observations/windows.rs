//! Each collector instant has two projections. Neither projection is an exchange ordering.
use crate::source::Book;
use std::cmp::min;
use std::collections::VecDeque;

const TTL: u64 = 100_000;
const MINIMUM: u64 = 10;
pub const DELAYS: [u64; 8] = [50, 500, 1000, 2000, 5000, 10000, 20000, 50000];

#[derive(Copy, Clone)]
struct Start {
    at: u64,
    pay: u64,
    receive: u64,
}

#[derive(Default)]
struct Direction {
    current: Option<Start>,
    pending: VecDeque<(Start, usize)>,
    total: u64,
    continuous: [u64; 8],
    boundary: [u64; 8],
    endpoint: [u64; 8],
    after_break: [u64; 8],
}

impl Direction {
    fn close(&mut self, end: u64) {
        if let Some(start) = self.current.take() {
            for (i, lag) in DELAYS.iter().enumerate() {
                self.continuous[i] += u64::from(end - start.at > *lag);
                self.boundary[i] += u64::from(end - start.at == *lag);
            }
        }
    }
    fn observe(&mut self, at: u64, next: u64, until: u64, buy: Book, sell: Book) {
        let deep = at < until && buy.ask_size >= MINIMUM && sell.bid_size >= MINIMUM;
        if deep && sell.bid * 10000 > buy.ask * 10005 {
            if self.current.is_none() {
                let open = Start {
                    at,
                    pay: buy.ask,
                    receive: sell.bid,
                };
                self.current = Some(open);
                self.pending.push_back((open, 0));
                self.total += 1;
            }
        } else {
            self.close(at);
        }
        // Endpoint observations use [at,next). New events at the exact
        // endpoint therefore take precedence over stale previous prices.
        for (start, index) in self.pending.iter_mut() {
            while *index < DELAYS.len() && start.at + DELAYS[*index] < next {
                if deep
                    && start.at + DELAYS[*index] < until
                    && buy.ask <= start.pay
                    && sell.bid >= start.receive
                {
                    self.endpoint[*index] += 1;
                    if self.current.is_none_or(|x| x.at != start.at) {
                        self.after_break[*index] += 1;
                    }
                }
                *index += 1;
            }
        }
        while self
            .pending
            .front()
            .is_some_and(|(_, i)| *i == DELAYS.len())
        {
            self.pending.pop_front();
        }
        if until < next {
            self.close(until.max(at));
        }
    }
}

#[derive(Default)]
pub struct Windows {
    latest: [Option<Book>; 2],
    both_fresh: u64,
    legs: [Direction; 2],
}

impl Windows {
    pub fn update(&mut self, leg: usize, b: Book) {
        self.latest[leg] = Some(b);
    }
    pub fn interval(&mut self, at: u64, next: u64) {
        if let [Some(a), Some(b)] = self.latest {
            let until = min(a.received, b.received) + TTL;
            self.both_fresh += until.min(next).saturating_sub(at);
            self.legs[0].observe(at, next, until, a, b);
            self.legs[1].observe(at, next, until, b, a);
        }
    }
    pub fn finish(&mut self, midnight: u64) {
        for leg in &mut self.legs {
            leg.close(midnight);
        }
    }
    pub fn report(&self) -> String {
        let [a, b] = &self.legs;
        let sum = |a: [u64; 8], b: [u64; 8]| -> [u64; 8] { std::array::from_fn(|i| a[i] + b[i]) };
        format!(
            r#"{{"buy_by_venue":[{},{}],"both_fresh_us":{},"continuous":{:?},"equal":{:?},"endpoint":{:?},"after_break":{:?}}}"#,
            a.total,
            b.total,
            self.both_fresh,
            sum(a.continuous, b.continuous),
            sum(a.boundary, b.boundary),
            sum(a.endpoint, b.endpoint),
            sum(a.after_break, b.after_break)
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn book(us: u64, bid: u64) -> Book {
        Book {
            received: us,
            ask: bid + 10,
            bid,
            ask_size: 10,
            bid_size: 10,
        }
    }
    #[test]
    fn exact_interruption_then_reappearance() {
        let mut w = Windows::default();
        w.update(0, book(0, 99990));
        w.update(1, book(0, 100051));
        w.interval(0, 50);
        w.update(1, book(50, 100050));
        w.interval(50, 499);
        w.update(1, book(499, 100051));
        w.interval(499, 100001);
        let first = &w.legs[0];
        assert_eq!(first.total, 2);
        assert_eq!(first.boundary[0], 1);
        assert_eq!(first.continuous[0], 1);
        assert_eq!(first.endpoint[0], 1);
        assert_eq!(first.after_break[1], 1);
        assert_eq!(w.both_fresh, 100000);
    }
    #[test]
    fn truncate_freshness_at_observation_boundary() {
        let mut w = Windows::default();
        w.update(0, book(0, 99990));
        w.update(1, book(1, 100051));
        w.interval(1, 51);
        w.finish(51);
        assert_eq!(w.both_fresh, 50);
        assert_eq!(w.legs[0].boundary[0], 1);
        assert_eq!(w.legs[0].endpoint[0], 0);
    }
    #[test]
    fn stale_at_exact_endpoint_is_not_executable_depth() {
        let mut w = Windows::default();
        w.update(0, book(0, 99990));
        w.update(1, book(99950, 100051));
        w.interval(99950, 110000);
        assert_eq!(w.legs[0].endpoint[0], 0);
        assert_eq!(w.legs[0].boundary[0], 1);
    }
}
