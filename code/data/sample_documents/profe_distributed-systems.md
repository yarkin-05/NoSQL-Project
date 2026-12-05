# Distributed Systems and Data Replication

A distributed system stores or processes information across multiple
computers. Replication keeps copies of data on more than one node, helping a
service remain available when a machine or network connection fails.

Replication requires a consistency strategy. In synchronous replication, a
write may wait for other replicas to confirm it. This can provide stronger
consistency but increase response time. Asynchronous replication can respond
quickly, although replicas may temporarily contain different values.

Some systems use a leader to coordinate writes. Other systems accept writes
on several nodes and reconcile conflicts later. Quorums let a system require
confirmation from a chosen number of replicas before a read or write is
considered complete.

Teams should choose a strategy based on availability, consistency, latency,
and recovery requirements. Monitoring replication lag and testing node
failures help confirm that the selected design behaves as expected.
