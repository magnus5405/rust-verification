use vec_stack_queue::{queue, stack};

fn main() {
    let mut stack = stack::VecStack::new();
    stack.push(1);
    let _top = stack.peek();

    let mut queue = queue::VecQueue::new();
    queue.enqueue(1);
    let _front = queue.front();
}
