//! Simple Vec-backed stack and queue data structures.

pub mod queue;
pub mod stack;

pub use queue::VecQueue;
pub use stack::VecStack;

pub fn queue_add_10_remove_5() -> Vec<i32> {
    let mut queue = VecQueue::new();

    let mut i = 0;
    while i < 10 {
        queue.enqueue(i);
        i += 1;
    }

    let mut removed = 0;
    while removed < 5 {
        queue.dequeue_unchecked();
        removed += 1;
    }

    queue.to_vec()
}

pub fn queue_example() -> i32 {
    let mut queue = VecQueue::new();

    queue.dequeue_unchecked()
}
