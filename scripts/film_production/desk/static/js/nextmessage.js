// barsheet: the next message, written while a turn runs. One per world (and one for the platform), held on this page like
// the turn itself, and sent in the conversation it was written in when that world's turn finishes. It is never sent by
// itself after a stop or an error, nor over a change or a learning Claude has just proposed there: sending closes those.
// No DOM here: claude.js draws it.

/** Why a held message has not gone. The first two go by themselves once the director has answered. */
export const WHY = {
  proposal: "Claude proposed a change there first. This is sent once you answer it.",
  learning: "Claude proposed a learning there first. This is sent once you answer it.",
  stopped: "The turn was stopped, so this was not sent.",
  error: "The turn ended with an error, so this was not sent.",
  unread: "The conversation could not be read, so this was not sent.",
  refused: "The desk refused this, so it was not sent.",
};
const PRESS = ["stopped", "error", "unread", "refused"]; // only the director's press sends it now

/**
 * read(message): the message's conversation as the server holds it ({proposal, learning}); free(message): no turn runs in
 * its world and its conversation is not being written; send(message): start its turn; changed(): what is held, or why,
 * is different.
 */
export function nextMessages({ read, free, send, changed }) {
  const held = new Map(); // world -> {text, ..., overOffer, why}

  /** Take the message out: to send it, to edit it or to drop it. */
  function take(world) {
    const message = held.get(world) || null;
    held.delete(world);
    if (message) changed();
    return message;
  }

  return {
    of: (world) => held.get(world) || null,
    all: () => [...held.values()],
    /** Hold a message; false when one is held already. `overOffer`: it was written with a proposal in view. */
    hold(world, message, why = null) {
      if (held.has(world)) return false;
      held.set(world, { ...message, why });
      changed();
      return true;
    },
    take,
    /** The world's turn ended without finishing: "stopped" or "error". */
    halt(world, why) {
      const message = held.get(world);
      if (!message) return;
      message.why = why;
      changed();
    },
    /** Nothing runs in the world any more, or he answered what was proposed: send the message unless something waits. */
    async next(world) {
      const message = held.get(world);
      if (!message || PRESS.includes(message.why)) return;
      message.why = null; // on its way again: a message typed now does not go before it
      let now = null;
      try {
        now = await read(message);
      } catch {
        now = null;
      }
      // it was taken back, or another turn began meanwhile: that turn's end asks again
      if (held.get(world) !== message || !free(message)) return;
      const offer = !now ? "unread" : message.overOffer ? null : now.proposal ? "proposal" : now.learning ? "learning" : null;
      if (offer) {
        message.why = offer;
        changed();
        return;
      }
      send(take(world));
    },
  };
}
