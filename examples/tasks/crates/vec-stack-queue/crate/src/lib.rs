//! Simple Vec-backed stack and queue data structures.

pub mod queue;
pub mod stack;

pub use queue::VecQueue;
pub use stack::VecStack;

pub fn transfer_stack_to_queue(stack: &mut VecStack, queue: &mut VecQueue) -> usize {
    let mut moved = 0;
    while let Some(value) = stack.pop() {
        queue.enqueue(value);
        moved += 1;
    }
    moved
}

pub fn drain_queue_to_stack(queue: &mut VecQueue, stack: &mut VecStack) -> usize {
    let mut moved = 0;
    while let Some(value) = queue.dequeue() {
        stack.push(value);
        moved += 1;
    }
    moved
}

pub fn reverse_values(values: &[i32]) -> Vec<i32> {
    let mut stack = VecStack::new();
    for value in values {
        stack.push(*value);
    }

    let mut reversed = Vec::new();
    while let Some(value) = stack.pop() {
        reversed.push(value);
    }
    reversed
}

pub fn rotate_left_once(values: &[i32]) -> Vec<i32> {
    let mut queue = VecQueue::new();
    for value in values {
        queue.enqueue(*value);
    }

    if let Some(front) = queue.dequeue() {
        queue.enqueue(front);
    }

    queue.to_vec()
}

